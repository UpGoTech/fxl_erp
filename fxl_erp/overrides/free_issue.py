"""Free-issue lines the drawing gives no weight for.

A part list sometimes prints ``0.000`` for a washer, a split pin or a strip of rubber.
Zero is not a weight ERPNext will keep: ``get_bom_material_detail()`` does
``qty or stock_qty or 1``, so a zero-quantity row arrives on the BOM as **1 kg** — a
kilogram of washer, and a BOM heavier than its drawing.

The rule here, agreed with the shop: on a **free-issue** line (item ``FIM``) a position
with pieces but no printed weight is carried at FIM's own ``weight_per_unit`` — 0.01 kg
per piece unless the item master says otherwise — and, failing that, at the fallback in
FXL ERP Settings. A printed weight is never touched, and no other item is affected:
steel prints its weight, and a steel row of zero is a data error worth seeing rather
than something to paper over.

The same rule is applied twice: on the BOM Creator's rows at submit (so the design and
its BOM total the same thing) and again in the BOM plan (so a tree that reached the
plan some other way still cannot produce a 1 kg line).
"""

import frappe
from frappe import _
from frappe.utils import flt

from fxl_erp.overrides.cutlist import FREE_ISSUE_ITEM, placeholder_qty

FIM_ITEM_CODE = FREE_ISSUE_ITEM


def per_piece_weight():
	"""kg per piece for a free-issue position with no weight of its own."""
	cached = getattr(frappe.local, "fxl_fim_per_piece", None)
	if cached is not None:
		return cached

	per_piece = flt(frappe.db.get_value("Item", FIM_ITEM_CODE, "weight_per_unit"))
	if not per_piece:
		per_piece = flt(frappe.db.get_single_value("FXL ERP Settings", "fxl_min_line_weight_kg"))
	if not per_piece:
		per_piece = 0.01

	frappe.local.fxl_fim_per_piece = per_piece
	return per_piece


def fill_missing_weights(doc):
	"""Give every weightless free-issue position a weight, and say which ones."""
	if not any(
		(row.get("item_code") or "") == FIM_ITEM_CODE and not flt(row.get("qty"))
		for row in doc.get("items") or []
	):
		return

	per_piece = per_piece_weight()
	filled = []
	for row in doc.get("items") or []:
		if (row.get("item_code") or "") != FIM_ITEM_CODE or flt(row.get("qty")):
			continue

		row.qty = placeholder_qty(row.get("fxl_pcs"), per_piece)
		row.fxl_wt_total = row.qty
		row.fxl_wt_per_pc = round(per_piece, 3)
		filled.append(row.get("part_number") or row.get("idx"))

	if filled:
		frappe.msgprint(
			_(
				"No weight printed for free-issue position(s) {0}; carried at {1} kg per piece "
				"so the BOM does not turn them into 1 kg lines."
			).format(", ".join(str(pos) for pos in filled), per_piece),
			indicator="orange",
			alert=True,
		)
