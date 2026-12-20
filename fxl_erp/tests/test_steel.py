"""Tests for the dimensional-steel arithmetic (fxl_erp.overrides.steel).

Pure functions on an in-memory spec, so they need no items, batches or stock.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from fxl_erp.overrides import steel
from fxl_erp.overrides.steel import _derive_weight, dims_text, kg_per_piece

PLATE = {"fxl_material_form": "Plate", "fxl_thickness_mm": 10, "fxl_density_gpcc": 7.85}
SECTION = {"fxl_material_form": "Section", "fxl_kg_per_m": 14.9}
UB = {"fxl_material_form": "Section", "fxl_kg_per_m": 25.0}


class TestWeightArithmetic(FrappeTestCase):
	def test_plate_1500x1200x10(self):
		"""The piece in the spec: 141.30 kg, so 3 pcs is 423.90 and 5 pcs is 706.50."""
		self.assertAlmostEqual(kg_per_piece(PLATE, 1500, 1200), 141.3, places=3)
		self.assertAlmostEqual(kg_per_piece(PLATE, 1500, 1200) * 5, 706.5, places=3)

	def test_plate_mill_size(self):
		self.assertAlmostEqual(kg_per_piece(PLATE, 6000, 1500), 706.5, places=3)

	def test_section_uses_kg_per_metre(self):
		"""ISMB 150 at 14.9 kg/m over 12 m is 178.80 kg."""
		self.assertAlmostEqual(kg_per_piece(SECTION, 12000), 178.8, places=3)

	def test_ub_designation_is_kg_per_metre_not_thickness(self):
		"""UB 203x133x25: the 25 is kg/m, so 12 m is 300 kg."""
		self.assertAlmostEqual(kg_per_piece(UB, 12000), 300.0, places=3)

	def test_missing_dimensions_weigh_nothing(self):
		self.assertEqual(kg_per_piece(PLATE, 0, 1200), 0)
		self.assertEqual(kg_per_piece({"fxl_material_form": "Other"}, 1500, 1200), 0)


class TestDimensionsText(FrappeTestCase):
	def test_plate_string_carries_thickness(self):
		self.assertEqual(dims_text(PLATE, 1500, 1200), "1500X1200X10")

	def test_section_string_is_length_only(self):
		self.assertEqual(dims_text(SECTION, 12000), "12000")

	def test_half_millimetre_survives(self):
		spec = {"fxl_material_form": "Plate", "fxl_thickness_mm": 7.5, "fxl_density_gpcc": 7.85}
		self.assertEqual(dims_text(spec, 1250, 2500), "1250X2500X7.5")


class TestRowDerivation(FrappeTestCase):
	def test_weight_per_piece_is_computed_from_dimensions(self):
		row = frappe._dict(fxl_dim_l_mm=1500, fxl_dim_w_mm=1200, fxl_pcs=3)
		_derive_weight(row, PLATE)
		self.assertAlmostEqual(row.fxl_wt_per_pc, 141.3, places=3)
		self.assertAlmostEqual(row.fxl_wt_total, 423.9, places=3)
		self.assertEqual(row.fxl_dims, "1500X1200X10")

	def test_piece_count_is_inferred_from_weight_when_blank(self):
		"""A receipt keyed in kg with the count missing still knows how many pieces."""
		row = frappe._dict(fxl_dim_l_mm=1500, fxl_dim_w_mm=1200, qty=423.9)
		_derive_weight(row, PLATE)
		self.assertEqual(row.fxl_pcs, 3)

	def test_section_never_carries_a_width(self):
		row = frappe._dict(fxl_dim_l_mm=12000, fxl_dim_w_mm=150, fxl_pcs=1)
		_derive_weight(row, SECTION)
		self.assertEqual(row.fxl_dim_w_mm, 0)
		self.assertAlmostEqual(row.fxl_wt_total, 178.8, places=3)


class TestEveryDocumentRequiresDimensions(FrappeTestCase):
	"""The ``*`` doc_event: any document that mentions a steel item.

	Uses plain objects and a patched item lookup, so no items or documents are created.
	"""

	SPECS = {
		"PL-E250-10MM": {
			"item_code": "PL-E250-10MM",
			"item_group": "Iron and Steel",
			"fxl_material_form": "Plate",
			"fxl_thickness_mm": 10,
			"fxl_density_gpcc": 7.85,
			"fxl_dimensional": 1,
		},
		"PL-NEW-10MM": {
			"item_code": "PL-NEW-10MM",
			"item_group": "Plates",
			"fxl_material_form": None,
			"fxl_dimensional": 0,
		},
		"MS SCRAP": {"item_code": "MS SCRAP", "item_group": "Steel Scrap", "fxl_dimensional": 0},
		"FXL062-46076031": {
			"item_code": "FXL062-46076031",
			"item_group": "Products",
			"fxl_dimensional": 0,
		},
	}

	class _Meta(object):
		class _DF(object):
			fieldname = "items"

		def get_table_fields(self):
			return [self._DF()]

	def setUp(self):
		self._orig_spec = steel.item_spec
		self._orig_group = steel._group_is_steel
		steel.item_spec = lambda code: self.SPECS.get(code, {})
		steel._group_is_steel = lambda group: group in ("Iron and Steel", "Plates")

	def tearDown(self):
		steel.item_spec = self._orig_spec
		steel._group_is_steel = self._orig_group

	def _doc(self, rows, doctype="Quotation", docstatus=0):
		doc = frappe.get_doc({"doctype": "Quotation"})
		doc.doctype = doctype
		doc.docstatus = docstatus
		doc.meta = self._Meta()
		doc.set("items", rows)
		return doc

	def _row(self, **kw):
		return frappe._dict(dict(idx=1, **kw))

	def test_steel_row_without_dimensions_is_refused(self):
		doc = self._doc([self._row(item_code="PL-E250-10MM")])
		self.assertRaises(frappe.ValidationError, steel.validate_any_document, doc)

	def test_steel_row_without_pieces_is_refused(self):
		doc = self._doc([self._row(item_code="PL-E250-10MM", fxl_dim_l_mm=1500, fxl_dim_w_mm=1200)])
		self.assertRaises(frappe.ValidationError, steel.validate_any_document, doc)

	def test_steel_row_with_dimensions_passes(self):
		doc = self._doc(
			[self._row(item_code="PL-E250-10MM", fxl_dim_l_mm=1500, fxl_dim_w_mm=1200, fxl_pcs=3)]
		)
		steel.validate_any_document(doc)
		self.assertAlmostEqual(doc.items[0].fxl_wt_per_pc, 141.3, places=3)

	def test_drawing_part_and_scrap_are_left_alone(self):
		doc = self._doc([self._row(item_code="FXL062-46076031"), self._row(item_code="MS SCRAP")])
		steel.validate_any_document(doc)

	def test_steel_item_without_material_form_is_refused(self):
		doc = self._doc(
			[self._row(item_code="PL-NEW-10MM", fxl_dim_l_mm=1, fxl_dim_w_mm=1, fxl_pcs=1)]
		)
		self.assertRaises(frappe.ValidationError, steel.validate_any_document, doc)

	def test_bom_and_bom_creator_keep_their_own_rule(self):
		for doctype in ("BOM", "BOM Creator"):
			steel.validate_any_document(self._doc([self._row(item_code="PL-E250-10MM")], doctype=doctype))
