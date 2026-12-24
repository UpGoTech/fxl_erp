"""Tests for the cut-size identity (fxl_erp.overrides.cutlist).

Plain ``unittest`` with no frappe import, so they run both inside bench
(``bench --site <site> run-tests --module fxl_erp.tests.test_cutlist``) and locally
with ``python -m unittest``.

The rows below are copied from TKIL part list 3M0091C0048004 (skirt board SKB/700/1800)
for FXL057, where six 10 mm plate positions of four different sizes arrive from the BOM
Creator as four cuts, and two identical 90x90 positions arrive as one line of 2 pcs.
"""

import unittest

from fxl_erp.overrides.cutlist import (
	FREE_ISSUE_PER_PIECE,
	Cut,
	allocate,
	cut_key,
	cuts_by_item,
	group_cuts,
	has_cut,
	placeholder_qty,
	size_text,
)


def row(item_code="PL-E250-10MM", length=0, width=0, qty=1.0, pcs=1, pos="0001", **kwargs):
	data = {
		"item_code": item_code,
		"uom": "Kg",
		"qty": qty,
		"fxl_dim_l_mm": length,
		"fxl_dim_w_mm": width,
		"fxl_pcs": pcs,
		"fxl_pos_no": pos,
		"part_number": pos,
		"part_name": "PLATE 10 THK IS1730 IS2062 E250BR",
		"description": "POS %s: PLATE 10 THK IS1730 IS2062 E250BR" % pos,
	}
	data.update(kwargs)
	return data


class TestIdentity(unittest.TestCase):
	def test_the_same_item_at_different_sizes_is_not_the_same_cut(self):
		self.assertNotEqual(
			cut_key(row(length=4600, width=135)),
			cut_key(row(length=135, width=50)),
		)

	def test_the_same_size_at_different_positions_is_the_same_cut(self):
		self.assertEqual(
			cut_key(row(length=90, width=90, pos="0016")),
			cut_key(row(length=90, width=90, pos="0022")),
		)

	def test_uom_and_item_are_part_of_the_identity(self):
		self.assertNotEqual(cut_key(row()), cut_key(row(item_code="PL-E250-12MM")))
		self.assertNotEqual(cut_key(row()), cut_key(row(uom="Nos")))

	def test_a_row_without_a_size_or_a_piece_count_is_not_a_cut(self):
		self.assertFalse(has_cut(row()))
		self.assertFalse(has_cut(row(length=500, pcs=0)))
		self.assertTrue(has_cut(row(length=500, pcs=2)))

	def test_free_issue_positions_never_collapse_into_one_line(self):
		free = [
			row(item_code="FIM", qty=9.28, pcs=116, pos="0016",
				part_name="FIM: STUD ROUND M16X50 (116 nos)"),
			row(item_code="FIM", qty=3.596, pcs=116, pos="0017",
				part_name="FIM: HX NUT M16 4 ISO4034 (116 nos)"),
			row(item_code="FIM", qty=0.0, pcs=1, pos="0020",
				part_name="FIM: PACKING 3 MM THK 65X8580LG (1 no)"),
		]
		cuts = group_cuts(free)
		self.assertEqual(len(cuts), 3)
		self.assertEqual([cut["fxl_pos_list"] for cut in cuts], ["0016", "0017", "0020"])
		self.assertEqual([cut["fxl_pcs"] for cut in cuts], [116, 116, 1])
		self.assertIn("STUD ROUND", cuts[0]["part_name"])

	def test_size_text_names_the_rectangle_not_the_thickness(self):
		self.assertEqual(size_text(4600, 135), "4600x135 mm")
		self.assertEqual(size_text(4290, 0), "4290 mm")
		self.assertEqual(size_text(0, 0), "")


class TestGrouping(unittest.TestCase):
	def setUp(self):
		self.rows = [
			row(length=4600, width=135, qty=91.138, pcs=2, pos="0002"),
			row(length=135, width=50, qty=12.480, pcs=32, pos="0003"),
			row(length=190, width=210, qty=16.320, pcs=6, pos="0005"),
			row(length=90, width=90, qty=1.272, pcs=2, pos="0017"),
			row(length=90, width=90, qty=1.272, pcs=2, pos="0022"),
		]

	def test_every_size_survives_the_merge(self):
		cuts = group_cuts(self.rows)
		self.assertEqual(len(cuts), 4)
		self.assertEqual(
			[(cut["fxl_dim_l_mm"], cut["fxl_dim_w_mm"]) for cut in cuts],
			[(4600.0, 135.0), (135.0, 50.0), (190.0, 210.0), (90.0, 90.0)],
		)

	def test_identical_positions_become_one_cut_of_two_pieces(self):
		twin = group_cuts([r for r in self.rows if r["fxl_pos_no"] in ("0017", "0022")])
		self.assertEqual(len(twin), 1)
		cut = twin[0]
		self.assertEqual(cut["fxl_pcs"], 4)
		self.assertEqual(cut["fxl_pos_list"], "0017, 0022")
		self.assertAlmostEqual(cut["qty"], 2.544)
		self.assertAlmostEqual(cut["fxl_wt_per_pc"], 0.636)

	def test_the_merged_weight_is_the_sum_of_the_positions(self):
		cuts = group_cuts(self.rows)
		self.assertAlmostEqual(sum(cut["qty"] for cut in cuts), 122.482)

	def test_pieces_are_summed_within_a_size(self):
		sizes = {cut["fxl_pcs"]: cut for cut in group_cuts(self.rows)}
		self.assertEqual(sizes[32]["fxl_pos_list"], "0003")
		self.assertEqual(sizes[6]["fxl_pos_list"], "0005")

	def test_the_cut_is_readable_on_the_row(self):
		cut = group_cuts([row(length=4600, width=135, qty=91.138, pcs=2)])[0]
		self.assertIn("4600x135 mm", cut["part_name"])
		self.assertIn("4600x135 mm", cut["description"])

	def test_the_size_is_not_appended_twice(self):
		source = row(length=4600, width=135, qty=91.138, pcs=2,
					part_name="PLATE 10 THK IS1730 IS2062 E250BR - 4600x135 mm")
		self.assertEqual(group_cuts([source])[0]["part_name"].count("4600x135"), 1)

	def test_excluded_rows_never_reach_the_bom(self):
		rows = self.rows + [row(length=500, width=500, exclude_from_bom=1, pos="0099")]
		self.assertEqual(len(group_cuts(self.rows)), len(group_cuts(rows)))

	def test_the_merged_row_answers_attribute_and_dict_access(self):
		cut = group_cuts(self.rows)[0]
		self.assertIsInstance(cut, Cut)
		self.assertEqual(cut.item_code, "PL-E250-10MM")
		self.assertEqual(cut.get("item_code"), "PL-E250-10MM")

	def test_cuts_by_item_keeps_order(self):
		grouped = cuts_by_item(self.rows + [row(item_code="PL-E250-12MM", length=497, width=456,
											  qty=39.856, pcs=2, pos="0006")])
		self.assertEqual(list(grouped), ["PL-E250-10MM", "PL-E250-12MM"])
		self.assertEqual(len(grouped["PL-E250-10MM"]), 4)


class TestAllocation(unittest.TestCase):
	def test_it_splits_by_the_weights(self):
		self.assertEqual(allocate(100, [60, 40]), [60.0, 40.0])

	def test_it_never_drifts_from_the_total(self):
		parts = allocate(1234.567, [3, 5, 7])
		self.assertEqual(round(sum(parts), 3), 1234.567)

	def test_the_remainder_lands_on_the_last_part(self):
		parts = allocate(100, [1, 1, 1])
		self.assertEqual(round(sum(parts), 3), 100.0)
		self.assertEqual(parts[-1], round(100 - parts[0] - parts[1], 3))

	def test_one_cut_takes_the_whole_quantity(self):
		self.assertEqual(allocate(10.5, [7]), [10.5])

	def test_zero_weights_share_equally(self):
		self.assertEqual(allocate(9, [0, 0, 0]), [3.0, 3.0, 3.0])

	def test_nothing_to_split(self):
		self.assertEqual(allocate(9, []), [])


if __name__ == "__main__":
	unittest.main()


class TestFreeIssuePlaceholder(unittest.TestCase):
	def test_a_weightless_position_gets_its_pieces_at_the_fallback(self):
		self.assertEqual(placeholder_qty(4, 0.01), 0.04)
		self.assertEqual(placeholder_qty(186, 0.01), 1.86)

	def test_one_piece_is_one_fallback_weight(self):
		self.assertEqual(placeholder_qty(1, 0.01), 0.01)

	def test_no_piece_count_still_gets_one_weight(self):
		self.assertEqual(placeholder_qty(0, 0.01), 0.01)

	def test_no_per_piece_falls_back_to_the_default(self):
		self.assertEqual(placeholder_qty(2, 0), round(2 * FREE_ISSUE_PER_PIECE, 3))
