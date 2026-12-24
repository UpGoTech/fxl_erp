"""Work Order: the required items of a drawing are its cuts, not its materials.

ERPNext builds ``required_items`` from the BOM through ``get_bom_items_as_dict()``,
which groups by ``item_code, stock_uom, operation`` — so even a BOM that carries one
line per cut arrives at the work order as one kg line per material, with no size on it.
Dimensional steel then refuses to save the work order at all (the ``*`` validation
wants a length, a width and a piece count on every steel row), which is exactly the
wall this override removes.

The rule here is conservative on purpose: **never re-derive a quantity ERPNext already
worked out.** The work order's consolidated total for an item is treated as the truth
and only *shared out* across that item's cuts, so reservations, transfer limits and
over-production arithmetic keep behaving as ERPNext intends.

* one cut for the item → the single existing row is stamped with its size;
* several cuts → the rows are separated, quantities split by each cut's share of the
  BOM, the remainder going to the last row so the total is exact;
* a work order that has already moved material is never rebuilt — it is left alone and
  flagged, because re-splitting it would rewrite a document the shop has acted on.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder

from fxl_erp.overrides.cutlist import allocate

CUT_FIELDS = (
	"fxl_dim_l_mm",
	"fxl_dim_w_mm",
	"fxl_dims",
	"fxl_pcs",
	"fxl_wt_per_pc",
	"fxl_wt_total",
	"fxl_pos_list",
)


class FXLWorkOrder(WorkOrder):
	"""A work order whose material rows keep the drawing's cut sizes."""

	def set_required_items(self, reset_only_qty=False, reset_source_warehouse=False):
		super().set_required_items(
			reset_only_qty=reset_only_qty, reset_source_warehouse=reset_source_warehouse
		)
		apply_cut_requirements(self)


def apply_cut_requirements(doc):
	"""Stamp the cut size on every required item, splitting where the item has cuts."""
	if not doc.get("bom_no") or not doc.get("qty"):
		return
	if doc.get("docstatus") == 2:
		return

	cuts = bom_cuts(doc.bom_no, doc.qty, use_multi_level_bom=cint(doc.get("use_multi_level_bom")))
	if not cuts:
		return

	for item_code, item_cuts in cuts.items():
		rows = [row for row in doc.get("required_items") or [] if row.item_code == item_code]
		if not rows:
			# ERPNext left the item out (non-stock, or not included in manufacturing).
			continue

		total = round(sum(cut["required_qty"] for cut in item_cuts), 3)
		quantities = allocate(total, [cut["required_qty"] for cut in item_cuts])

		if len(rows) == len(item_cuts):
			for row, cut, required_qty in zip(rows, item_cuts, quantities):
				_stamp(row, cut, required_qty)
			continue

		if len(item_cuts) == 1:
			_stamp(rows[0], item_cuts[0])
			continue

		_rebuild(doc, item_code, rows, item_cuts, quantities)


def _stamp(row, cut, required_qty=None):
	for field in CUT_FIELDS:
		row.set(field, cut.get(field))
	if not row.get("fxl_dims"):
		row.fxl_dims = _dims_text(row)
	if required_qty is not None:
		row.required_qty = required_qty


def _dims_text(row):
	from fxl_erp.overrides.steel import dims_text, item_spec

	spec = item_spec(row.item_code)
	return dims_text(spec, flt(row.get("fxl_dim_l_mm")), flt(row.get("fxl_dim_w_mm"))) or ""


def _rebuild(doc, item_code, rows, item_cuts, quantities):
	"""Replace the item's consolidated row with one row per cut."""
	if any(flt(row.get("transferred_qty")) or flt(row.get("requested_qty")) for row in rows):
		frappe.msgprint(
			_(
				"{0}: the work order has already moved material for this item, so its rows "
				"were left as they are. Split the requirement by hand if the cuts changed."
			).format(frappe.bold(item_code)),
			indicator="orange",
			alert=True,
		)
		return

	template = rows[0]
	template_row = template.as_dict()

	for row in rows:
		doc.remove(row)

	for cut, required_qty in zip(item_cuts, quantities):
		row = {key: value for key, value in template_row.items() if key not in ("name", "idx", "doctype")}
		row["required_qty"] = required_qty
		for field in CUT_FIELDS:
			row[field] = cut.get(field)
		if not row.get("fxl_dims"):
			row["fxl_dims"] = dims_text_for(row["item_code"], row["fxl_dim_l_mm"], row["fxl_dim_w_mm"])
		doc.append("required_items", row)


def dims_text_for(item_code, length, width):
	from fxl_erp.overrides.steel import dims_text, item_spec

	return dims_text(item_spec(item_code), flt(length), flt(width)) or ""


def bom_cuts(bom_no, qty, use_multi_level_bom=False):
	"""``{item_code: [cut]}`` for one work order quantity, straight from the BOM.

	The BOM document is loaded rather than queried with a field list: a child-table
	query can come back with a reduced field set, and an incomplete row matches nothing
	at all, silently.

	Each BOM row already *is* a cut since 0.13.36, so the rows are used as they are —
	a row without a length (a free-issue line) is left to ERPNext's own consolidation.
	The scaling matches ERPNext's: ``stock_qty / bom.quantity × work order qty``.

	``use_multi_level_bom`` defaults to 1 on this site. It is harmless while every row
	is ``do_not_explode`` (then the explosion is the BOM itself); where a row really does
	explode a sub-assembly's BOM, the child's materials merge into the parent's rows and
	the parent's cuts no longer describe those quantities — the cuts are skipped there and
	ERPNext's own grouping stands.
	"""
	bom = frappe.get_doc("BOM", bom_no)
	bom_qty = flt(bom.get("quantity")) or 1
	scale = flt(qty) / bom_qty

	rows = [row for row in bom.get("items") or [] if cint(row.get("include_item_in_manufacturing"))]
	if use_multi_level_bom and any(
		row.get("bom_no") and not cint(row.get("do_not_explode")) for row in rows
	):
		return {}

	grouped = {}
	for row in rows:
		if not flt(row.get("fxl_dim_l_mm")):
			continue
		cut = {field: row.get(field) for field in CUT_FIELDS}
		cut["required_qty"] = round(flt(row.get("stock_qty") or row.get("qty")) * scale, 3)
		grouped.setdefault(row.item_code, []).append(cut)
	return grouped
