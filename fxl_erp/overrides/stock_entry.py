"""Stock Entry: the work order's cut sizes reach the material rows.

``make_stock_entry`` builds its rows from ``get_pro_order_required_items()``, which
keys by item code — so a transfer for a work order with four 12 mm plate cuts arrives
as one row of plate with no size, and the steel validation (which wants a size on every
row, and a batch before submit) stops it there.

This hook runs at ``before_validate``, the documented point for shaping rows, and does
the same conservative thing the work order does: keep the quantity the entry already
holds and **share it out** across the work order's cuts for that item, pro-rata by the
requirement, the last row taking the remainder. A row already carrying a batch is left
alone — its pieces have been picked, and a picked batch cannot be split.

Wired on the ``Stock Entry`` ``before_validate`` doc_event (hooks.py).
"""

import frappe
from frappe.utils import flt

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

# a cloned row is a new row: its identity, its batch and its pre-computed tax split
# belong to the row it was copied from, not to the clone
CLONE_SKIP = (
	"name",
	"idx",
	"doctype",
	"parent",
	"parentfield",
	"parenttype",
	"batch_no",
	"serial_and_batch_bundle",
	"serial_no",
)


def carry_cut_sizes(doc, method=None):
	if doc.get("docstatus") == 2 or not doc.get("work_order"):
		return
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
		return

	cuts = _work_order_cuts(doc.work_order)
	if not cuts:
		return

	index = 0
	for row in list(doc.get("items") or []):
		item_cuts = cuts.get(row.get("item_code"))
		if not item_cuts:
			index += 1
			continue

		if len(item_cuts) == 1:
			_stamp(row, item_cuts[0])
			index += 1
			continue

		if row.get("batch_no") or row.get("serial_and_batch_bundle"):
			# Pieces already picked: the row is what the shop actually took.
			index += 1
			continue

		clones = _split(row, item_cuts)
		doc.remove(row)
		for offset, clone in enumerate(clones):
			doc.append("items", clone, position=index + offset)
		index += len(clones)

	for idx, row in enumerate(doc.get("items") or [], start=1):
		row.idx = idx


def _split(row, item_cuts):
	"""One row per cut, carrying the row's quantity shared out by requirement."""
	template = {
		key: value for key, value in row.as_dict().items() if key not in CLONE_SKIP
	}
	total = flt(row.get("transfer_qty") or row.get("qty"))
	quantities = allocate(total, [flt(cut.get("required_qty")) or 1 for cut in item_cuts])

	# UOM conversion: keep qty and transfer_qty in step with the original row
	factor = (flt(row.get("transfer_qty")) / flt(row.get("qty"))) if flt(row.get("qty")) else 1
	factor = factor or 1

	clones = []
	for cut, quantity in zip(item_cuts, quantities):
		clone = dict(template)
		clone["transfer_qty"] = quantity
		clone["qty"] = round(quantity / factor, 3)
		for field in CUT_FIELDS:
			clone[field] = cut.get(field)
		clones.append(clone)
	return clones


def _stamp(row, cut):
	for field in CUT_FIELDS:
		row.set(field, cut.get(field))


def _work_order_cuts(work_order):
	"""``{item_code: [cut]}`` from the work order's required items."""
	rows = frappe.get_all(
		"Work Order Item",
		filters={"parent": work_order},
		fields=[
			"item_code",
			"required_qty",
			"fxl_dim_l_mm",
			"fxl_dim_w_mm",
			"fxl_dims",
			"fxl_pcs",
			"fxl_wt_per_pc",
			"fxl_pos_list",
		],
		order_by="idx asc",
		limit_page_length=0,
	)
	grouped = {}
	for row in rows:
		if not flt(row.get("fxl_dim_l_mm")):
			continue
		grouped.setdefault(row.item_code, []).append(row)
	return grouped
