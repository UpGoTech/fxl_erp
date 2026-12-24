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

from fxl_erp.overrides.cutlist import allocate, group_cuts

CUT_FIELDS = (
	"fxl_dim_l_mm",
	"fxl_dim_w_mm",
	"fxl_dims",
	"fxl_pcs",
	"fxl_wt_per_pc",
	"fxl_wt_total",
	"fxl_pos_list",
)

BOM_ITEM_FIELDS = (
	"item_code",
	"stock_qty",
	"qty",
	"uom",
	"include_item_in_manufacturing",
	"fxl_dim_l_mm",
	"fxl_dim_w_mm",
	"fxl_dims",
	"fxl_pcs",
	"fxl_wt_per_pc",
	"fxl_pos_list",
	"part_name",
	"part_number",
	"description",
	"item_name",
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
	if not doc.get("bom_no") or not doc.get("qty") or cint(doc.get("use_multi_level_bom")):
		return
	if doc.get("docstatus") == 2:
		return

	cuts = bom_cuts(doc.bom_no, doc.qty)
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


def bom_cuts(bom_no, qty):
	"""``{item_code: [cut]}`` for one work order quantity, from the BOM's own rows.

	The BOM is read directly rather than through ``get_bom_items_as_dict`` because that
	helper's whole job is the grouping this override exists to undo. The scaling matches
	ERPNext's: ``stock_qty / bom.quantity × work order qty``.
	"""
	bom_qty = flt(frappe.db.get_value("BOM", bom_no, "quantity")) or 1
	rows = frappe.get_all(
		"BOM Item",
		filters={"parent": bom_no, "docstatus": ("<", 2), "include_item_in_manufacturing": 1},
		fields=list(BOM_ITEM_FIELDS),
		order_by="idx asc",
		limit_page_length=0,
	)
	if not rows:
		return {}

	scale = flt(qty) / bom_qty
	grouped = {}
	for cut in group_cuts(rows):
		cut["required_qty"] = round(flt(cut["qty"]) * scale, 3)
		grouped.setdefault(cut["item_code"], []).append(cut)
	return grouped
