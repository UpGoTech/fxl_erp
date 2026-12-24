"""BOM Creator → BOM: one BOM line per cut size.

ERPNext's ``PartTreePlan.merge_rows()`` keys the merge on ``(item_code, uom)``, so a
drawing's four 12 mm plate positions come out as one kg line with no size on it. This
override keeps the cut: the key becomes ``(item_code, uom, length, width)`` (see
``overrides.cutlist``) and the row payload carries the size, the piece count, the
per-piece weight and the drawing positions straight onto the BOM row.

Wired through ``extend_doctype_class`` in hooks.py, so no core file is patched.

What the BOM row gets (all pre-existing BOM Item fields, one new one):

* ``fxl_dim_l_mm`` / ``fxl_dim_w_mm`` / ``fxl_dims`` — the cut, and its audit string
  (``4300X456X12``) used by the steel checks;
* ``fxl_pcs`` — how many pieces of that cut the drawing needs;
* ``fxl_wt_per_pc`` / ``fxl_wt_total`` — weight per piece and the row's kg;
* ``fxl_pos_list`` — the drawing position numbers that merged into the row
  (``0005, 0006``), so a merged line still traces back to the part list.

Identical positions merge (two 485x100 plates at POS 060 and 065 are one line of 2
pcs); different sizes never merge. Paint area is per row (qty × coefficient), so
``fxl_paint_area_m2`` is unchanged.
"""

from erpnext.manufacturing.doctype.bom_creator.bom_creator import BOMCreator
from erpnext.manufacturing.doctype.bom_creator.part_tree_plan import PartTreePlan

from fxl_erp.overrides.cutlist import Cut, group_cuts
from fxl_erp.overrides.free_issue import FIM_ITEM_CODE

CUT_FIELDS = (
	"fxl_dim_l_mm",
	"fxl_dim_w_mm",
	"fxl_dims",
	"fxl_pcs",
	"fxl_wt_per_pc",
	"fxl_wt_total",
	"fxl_pos_list",
)


class FXLBOMPlan(PartTreePlan):
	"""The part-tree plan, merging by cut size instead of by item."""

	def merge_rows(self, node_id):
		cuts = group_cuts(self.children[node_id])
		return [(cut, cut["qty"]) for cut in cuts]

	def get_bom_item(self, item_code, qty, uom, boms, part=None):
		row = super().get_bom_item(item_code, qty, uom, boms, part)
		if not isinstance(part, Cut):
			return row

		# A free-issue position the drawing gives no weight for must not reach the BOM as
		# zero — ERPNext would write a 1 kg line. Same rule as the BOM Creator's own save.
		if not qty and (item_code or "") == FIM_ITEM_CODE:
			from fxl_erp.overrides.free_issue import per_piece_weight, placeholder_qty

			qty = placeholder_qty(part.get("fxl_pcs"), per_piece_weight())
			row["qty"] = qty

		row["description"] = part["description"]
		for field in CUT_FIELDS:
			row[field] = part.get(field)

		# The design row usually carries the audit string already (the BOM Creator's save
		# derives it); derive it when a row was written by hand, so every cut line has one.
		if not row.get("fxl_dims") and part.get("fxl_dim_l_mm"):
			from fxl_erp.overrides.steel import dims_text, item_spec

			row["fxl_dims"] = dims_text(
				item_spec(item_code), part.get("fxl_dim_l_mm"), part.get("fxl_dim_w_mm")
			)

		# A BOM of quantity > 1 scales the row's kg but not the drawing's piece count;
		# keep the two consistent (weight per piece is per piece either way).
		row["fxl_wt_total"] = qty
		pcs = part.get("fxl_pcs")
		if pcs:
			row["fxl_wt_per_pc"] = round(qty / pcs, 3)
		return row


class FXLBOMCreator(BOMCreator):
	"""BOM Creator with the cut-size plan (operations-based designs keep the core plan)."""

	def get_bom_plan(self):
		if self.track_semi_finished_goods:
			return super().get_bom_plan()
		return FXLBOMPlan(self)
