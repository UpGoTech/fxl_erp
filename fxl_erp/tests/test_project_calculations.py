"""Tests for the Project order-value rules (fxl_erp.overrides.project).

These exercise the computation directly on an in-memory document, so they run
without creating Projects on the site.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from fxl_erp.overrides.project import validate


def _project(**fields):
	doc = frappe.get_doc({"doctype": "Project", "project_name": "Test Project", **fields})
	return doc


class TestProjectCalculations(FrappeTestCase):
	def test_value_kg_uom(self):
		doc = _project(fxl_order_qty=1500, fxl_order_uom="KG", fxl_rate_per_kg=85, fxl_gst_rate=18)
		validate(doc)
		self.assertEqual(doc.fxl_order_value, 127500.0)
		self.assertEqual(doc.fxl_gst_amount, 22950.0)
		self.assertEqual(doc.fxl_total_order_value, 150450.0)

	def test_value_mt_uom_converts_to_kg(self):
		"""Rate is per KG, so 12.5 MT at 85/kg is 12500 kg."""
		doc = _project(fxl_order_qty=12.5, fxl_order_uom="MT", fxl_rate_per_kg=85, fxl_gst_rate=18)
		validate(doc)
		self.assertEqual(doc.fxl_order_value, 1062500.0)
		self.assertEqual(doc.fxl_gst_amount, 191250.0)
		self.assertEqual(doc.fxl_total_order_value, 1253750.0)

	def test_milestone_amounts_split_order_value(self):
		doc = _project(
			fxl_order_qty=1000,
			fxl_order_uom="KG",
			fxl_rate_per_kg=100,
			fxl_gst_rate=18,
			fxl_payment_milestones=[
				{"milestone": "Advance", "percentage": 30},
				{"milestone": "RM Advance", "percentage": 20},
				{"milestone": "Black Inspection", "percentage": 25},
				{"milestone": "Final Invoice", "percentage": 25},
			],
		)
		validate(doc)
		self.assertEqual([m.amount for m in doc.fxl_payment_milestones], [30000.0, 20000.0, 25000.0, 25000.0])

	def test_milestones_over_100_percent_rejected(self):
		doc = _project(
			fxl_order_qty=1000,
			fxl_order_uom="KG",
			fxl_rate_per_kg=100,
			fxl_payment_milestones=[
				{"milestone": "Advance", "percentage": 80},
				{"milestone": "Final Invoice", "percentage": 40},
			],
		)
		self.assertRaises(frappe.ValidationError, validate, doc)

	def test_naming_series_backfilled(self):
		doc = _project(fxl_order_qty=1, fxl_rate_per_kg=1)
		validate(doc)
		self.assertEqual(doc.naming_series, "FXL.###")

	def test_company_falls_back_to_site_default(self):
		"""Company is hidden on this single-company site; it must never end up blank."""
		from unittest.mock import patch

		doc = _project(fxl_order_qty=1, fxl_rate_per_kg=1)
		with (
			patch("frappe.defaults.get_user_default", return_value=None),
			patch("frappe.db.get_single_value", return_value="FabriXcel Private Limited"),
		):
			validate(doc)
		self.assertEqual(doc.company, "FabriXcel Private Limited")

	def test_existing_company_is_not_overwritten(self):
		from unittest.mock import patch

		doc = _project(fxl_order_qty=1, fxl_rate_per_kg=1, company="Another Co")
		with patch("frappe.db.get_single_value", return_value="FabriXcel Private Limited"):
			validate(doc)
		self.assertEqual(doc.company, "Another Co")

	def test_qty_mt_field_from_kg(self):
		"""The list view column is always MT, rounded to two decimals: 87007.878 kg is 87.01 MT."""
		doc = _project(fxl_order_qty=87007.878, fxl_order_uom="KG", fxl_rate_per_kg=105.449347931)
		validate(doc)
		self.assertEqual(doc.fxl_order_qty_mt, 87.01)

	def test_qty_mt_field_from_mt(self):
		doc = _project(fxl_order_qty=650, fxl_order_uom="MT", fxl_rate_per_kg=109.335)
		validate(doc)
		self.assertEqual(doc.fxl_order_qty_mt, 650.0)

	def test_qty_mt_field_rounds_to_two_decimals(self):
		"""22703.206 kg is 22.7032 MT, stored as 22.7 - two decimals, not three."""
		doc = _project(fxl_order_qty=22703.206, fxl_order_uom="KG", fxl_rate_per_kg=145.000005726)
		validate(doc)
		self.assertEqual(doc.fxl_order_qty_mt, 22.7)

	def test_qty_mt_field_small_kg(self):
		"""180 kg is 0.18 MT - sub-tonne orders keep their value in MT."""
		doc = _project(fxl_order_qty=180, fxl_order_uom="KG", fxl_rate_per_kg=170)
		validate(doc)
		self.assertEqual(doc.fxl_order_qty_mt, 0.18)
