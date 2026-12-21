"""Tests for the painting area arithmetic (fxl_erp.overrides.paint).

These are plain ``unittest`` cases with no frappe import, so they run both inside
bench (`bench --site <site> run-tests --module fxl_erp.tests.test_paint_area`) and
locally with ``python -m unittest``.

Expected numbers come from the FXL062 drawing list: 10 drawings, 10,384.6 kg
manufacturing weight, 85% of it plate at 8 mm painted both faces and 15% sections
of 0.29 m²/m at 6.85 kg/m.
"""

import unittest

from fxl_erp.overrides.paint import (
	area_per_mt,
	bom_line_area,
	creator_tree_area,
	creator_tree_leaves,
	line_area,
	plate_area_per_kg,
	round_area,
	section_area_per_kg,
	sum_areas,
)

# Sheet-derived constants for FXL062, so the arithmetic can be checked against the
# drawing list rather than against itself.
PLATE_8MM_BOTH_FACES = 0.0318471
SECTION_ISA_75 = 0.0423358
FXL062_MFG_KG = 10384.6
BLENDED = 0.85 * PLATE_8MM_BOTH_FACES + 0.15 * SECTION_ISA_75


class TestCoefficients(unittest.TestCase):
	def test_plate_both_faces(self):
		"""1 m² of 8 mm plate weighs 62.8 kg, so 1 kg is 0.0159 m² per face."""
		self.assertAlmostEqual(plate_area_per_kg(8, 2), 0.0318471, places=6)

	def test_plate_one_face_is_half(self):
		self.assertAlmostEqual(
			plate_area_per_kg(12, 1) * 2, plate_area_per_kg(12, 2), places=9
		)

	def test_plate_thickness_scales_area_down(self):
		"""Twice the thickness is half the area for the same weight."""
		self.assertAlmostEqual(plate_area_per_kg(16) * 2, plate_area_per_kg(8), places=9)

	def test_missing_thickness_is_zero_not_an_error(self):
		"""A blank thickness must not stop a BOM from saving."""
		self.assertEqual(plate_area_per_kg(0), 0.0)
		self.assertEqual(plate_area_per_kg(None), 0.0)

	def test_section_coefficient(self):
		"""ISA 75×75×6: 0.29 m²/m at 6.85 kg/m."""
		self.assertAlmostEqual(section_area_per_kg(0.29, 6.85), SECTION_ISA_75, places=6)

	def test_section_needs_a_weight(self):
		self.assertEqual(section_area_per_kg(0.29, 0), 0.0)


class TestTotals(unittest.TestCase):
	def test_line_area(self):
		self.assertAlmostEqual(line_area(100, 0.0318), 3.18, places=6)

	def test_blank_qty_or_coefficient_is_zero(self):
		self.assertEqual(line_area(None, 0.0318), 0.0)
		self.assertEqual(line_area(5, None), 0.0)

	def test_area_per_mt(self):
		"""10.38 MT of chutes at the blended coefficient is ~347 m², i.e. 33.4 m²/MT."""
		area = FXL062_MFG_KG * BLENDED
		self.assertAlmostEqual(round_area(area), 347.06, delta=0.05)
		self.assertAlmostEqual(round_area(area_per_mt(area, FXL062_MFG_KG)), 33.42, delta=0.01)

	def test_area_per_mt_without_weight(self):
		self.assertEqual(area_per_mt(347.03, 0), 0.0)

	def test_sum_areas_skips_flagged_rows(self):
		rows = [
			{"qty": 10, "area_per_unit": 2, "skip": 0},
			{"qty": 10, "area_per_unit": 2, "skip": 1},
		]
		self.assertEqual(sum_areas(rows, skip_key="skip"), 20.0)


class TestSubAssemblyRule(unittest.TestCase):
	def test_subassembly_without_per_unit_area_contributes_nothing(self):
		"""A child total must never be reused as a per-unit coefficient."""
		self.assertEqual(bom_line_area(2, 0, is_subassembly=True), 0.0)

	def test_subassembly_area_is_per_unit(self):
		"""Child BOM: 4 m² for quantity 2 → 2 m² per unit; 3 units → 6 m²."""
		self.assertEqual(bom_line_area(3, 2.0, is_subassembly=True), 6.0)


class TestBomCreatorTree(unittest.TestCase):
	def _tree(self, fg_qty=1):
		"""FG → (plate, sub-assembly → bolt)."""
		return [
			{"node_id": 1, "parent_node_id": 0, "qty": fg_qty, "item_code": "FG",
			 "area_per_unit": 0, "is_paintable": 1},
			{"node_id": 2, "parent_node_id": 1, "qty": 100, "stock_qty": 100,
			 "item_code": "PLATE", "area_per_unit": 0.0318471, "is_paintable": 1},
			{"node_id": 3, "parent_node_id": 1, "qty": 1, "item_code": "SA-1",
			 "area_per_unit": 0, "is_paintable": 1},
			{"node_id": 4, "parent_node_id": 3, "qty": 5, "stock_qty": 5,
			 "item_code": "SA-PLATE", "area_per_unit": 0.02, "is_paintable": 1},
		]

	def test_leaves_only(self):
		"""100 kg of plate plus 5 kg inside the sub-assembly; the assembly row adds nothing."""
		self.assertAlmostEqual(creator_tree_area(self._tree()), 3.18471 + 0.1, places=6)

	def test_quantity_multiplies_down_the_path(self):
		"""Two finished goods double every leaf under them."""
		self.assertAlmostEqual(
			creator_tree_area(self._tree(fg_qty=2)), 2 * (3.18471 + 0.1), places=6
		)

	def test_nested_quantity_compounds(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 3, "item_code": "SA"},
			{"node_id": 3, "parent_node_id": 2, "qty": 4, "stock_qty": 4,
			 "item_code": "LEAF", "area_per_unit": 1.0, "is_paintable": 1},
		]
		self.assertEqual(creator_tree_area(rows), 12.0)

	def test_uom_conversion_uses_stock_quantity(self):
		"""A line entered in pieces but stocked in metres: 2 pcs × 6 m each."""
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 2, "stock_qty": 12,
			 "item_code": "SECTION", "area_per_unit": 0.5, "is_paintable": 1},
		]
		self.assertEqual(creator_tree_area(rows), 6.0)

	def test_unpainted_and_excluded_rows_are_skipped(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 10, "stock_qty": 10,
			 "item_code": "FASTENER", "area_per_unit": 0.01, "is_paintable": 0},
			{"node_id": 3, "parent_node_id": 1, "qty": 10, "stock_qty": 10,
			 "item_code": "REMOVED", "area_per_unit": 0.5, "is_paintable": 1,
			 "exclude_from_bom": True},
		]
		self.assertEqual(creator_tree_area(rows), 0.0)

	def test_empty_and_malformed_trees_do_not_raise(self):
		self.assertEqual(creator_tree_area([]), 0.0)
		self.assertEqual(creator_tree_area(None), 0.0)
		# A row that is its own ancestor must terminate instead of recursing forever.
		loop = [{"node_id": 1, "parent_node_id": 1, "qty": 1, "item_code": "X",
				 "area_per_unit": 1.0, "is_paintable": 1}]
		self.assertEqual(creator_tree_area(loop), 0.0)

	def test_tree_without_a_finished_good_row_still_sums(self):
		"""Rows whose parent is absent are roots — the documented fallback."""
		rows = [
			{"node_id": 7, "parent_node_id": 99, "qty": 2, "stock_qty": 2,
			 "item_code": "PLATE", "area_per_unit": 0.5, "is_paintable": 1},
		]
		self.assertEqual(creator_tree_area(rows), 1.0)


class TestCreatorTreeLeaves(unittest.TestCase):
	"""The walk the material summary groups by item: leaves, path quantities, multiplier."""

	def test_leaves_carry_path_quantity_and_stock_uom_quantity(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 2, "stock_qty": 2,
			 "item_code": "PLATE", "area_per_unit": 0.5, "is_paintable": 1},
			{"node_id": 3, "parent_node_id": 2, "qty": 3, "stock_qty": 3,
			 "item_code": "BOLT", "area_per_unit": 0.0, "is_paintable": 0},
		]
		leaves = creator_tree_leaves(rows)
		self.assertEqual([(row["item_code"], qty, units, count) for row, qty, units, count in leaves],
						 [("BOLT", 6.0, 6.0, 2.0)])

	def test_multiplier_builds_more_than_one(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 2, "stock_qty": 2,
			 "item_code": "PLATE", "area_per_unit": 0.5, "is_paintable": 1},
		]
		leaves = creator_tree_leaves(rows, multiplier=3)
		self.assertEqual([(row["item_code"], qty, units, count) for row, qty, units, count in leaves],
						 [("PLATE", 6.0, 6.0, 3.0)])

	def test_excluded_and_itemless_rows_are_not_material(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 5, "stock_qty": 5,
			 "item_code": "EXCLUDED", "exclude_from_bom": 1, "area_per_unit": 0.5},
			{"node_id": 3, "parent_node_id": 1, "qty": 5, "stock_qty": 5},
		]
		self.assertEqual(creator_tree_leaves(rows), [])

	def test_area_is_the_leaves_with_a_coefficient(self):
		rows = [
			{"node_id": 1, "parent_node_id": 0, "qty": 1, "item_code": "FG"},
			{"node_id": 2, "parent_node_id": 1, "qty": 2, "stock_qty": 2,
			 "item_code": "PLATE", "area_per_unit": 0.5, "is_paintable": 1},
			{"node_id": 3, "parent_node_id": 1, "qty": 4, "stock_qty": 4,
			 "item_code": "FIM", "area_per_unit": 0.01, "is_paintable": 0},
		]
		self.assertAlmostEqual(creator_tree_area(rows), 1.0, places=9)


class TestFxl062DrawingList(unittest.TestCase):
	"""The ten drawings of FXL062, priced at 221/kg on manufacturing weight."""

	WEIGHTS = [1398.1, 202.1, 970.3, 858.9, 345.3, 302.8, 2963.2, 3016.6, 315.1, 12.2]

	def test_drawing_weights_sum_to_the_po(self):
		self.assertAlmostEqual(sum(self.WEIGHTS), FXL062_MFG_KG, places=1)

	def test_area_per_drawing(self):
		areas = [weight * BLENDED for weight in self.WEIGHTS]
		self.assertAlmostEqual(round_area(sum(areas)), 347.06, delta=0.05)
		# Two offs of the connecting chute (2 × 1,511.8 kg) outweigh two offs of its
		# liner only on unit weight; on line weight the liner is the heaviest, so it
		# carries the most paint.
		self.assertEqual(areas.index(max(areas)), 7)
		self.assertEqual(max(self.WEIGHTS), self.WEIGHTS[7])


if __name__ == "__main__":
	unittest.main()
