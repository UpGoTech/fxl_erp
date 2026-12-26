# Copyright (c) 2026, UpGo Technologies
# For license information, please see license.txt
"""The tonnage arithmetic, without a site.

`get_overview()` needs frappe.db; `summarise()` does not, which is the whole point of
the split. These tests pin the four numbers the page claims to show and the two rules
that are easy to get wrong: a Nos work order's qty is not kilograms, and cancelled
orders never count.
"""

import sys
import types
import unittest

# `project_tonnage` imports frappe at module level for the whitelisted fetch. The
# arithmetic under test never calls it, so a stub is enough and the test runs anywhere.
if "frappe" not in sys.modules:
	frappe_stub = types.ModuleType("frappe")
	frappe_stub.whitelist = lambda *a, **k: (lambda fn: fn)
	frappe_stub.parse_json = lambda value: value
	frappe_stub._dict = dict
	frappe_stub.utils = types.SimpleNamespace(nowdate=lambda: "2026-12-26")
	sys.modules["frappe"] = frappe_stub

from fxl_erp.fxl_erp.page.project_tonnage.project_tonnage import summarise  # noqa: E402


def project(name, qty_mt, **kwargs):
	row = {
		"name": name,
		"project_name": kwargs.get("project_name", name + " project"),
		"customer": kwargs.get("customer", "Takraf India Private Limited"),
		"status": kwargs.get("status", "Open"),
		"expected_start_date": kwargs.get("start"),
		"expected_end_date": kwargs.get("end", "2026-12-31"),
		"fxl_order_qty_mt": qty_mt,
		"fxl_total_order_value": kwargs.get("value", 0),
		"fxl_client_po_no": kwargs.get("po", ""),
		"fxl_transport_scope": kwargs.get("scope", "FXL Scope"),
	}
	return row


class TestSummarise(unittest.TestCase):
	def test_tonnage_is_kg_over_1000_and_balance_is_order_minus_released(self):
		projects = [project("FXL029", 10.69)]
		so_map = {"FXL029": {"orders": 1, "kg": 10693.5, "value": 1722169.29, "lots": ["1"]}}

		rows, totals = summarise(projects, so_map, {})

		self.assertEqual(rows[0]["order_mt"], 10.69)
		self.assertEqual(rows[0]["so_mt"], 10.69)
		self.assertEqual(rows[0]["balance_mt"], 0.0)
		self.assertEqual(rows[0]["lots"], ["1"])
		self.assertEqual(totals["released_pct"], 100.0)

	def test_partial_release_leaves_a_balance(self):
		projects = [project("FXL033", 1000.0)]
		so_map = {"FXL033": {"orders": 2, "kg": 250000.0, "value": 0, "lots": ["1", "2"]}}

		rows, totals = summarise(projects, so_map, {})

		self.assertEqual(rows[0]["so_mt"], 250.0)
		self.assertEqual(rows[0]["balance_mt"], 750.0)
		self.assertEqual(totals["lots"], 2)
		self.assertEqual(totals["released_pct"], 25.0)

	def test_work_order_tonnage_is_added_separately_from_released(self):
		projects = [project("FXL062", 10.38)]
		so_map = {"FXL062": {"orders": 1, "kg": 10384.6, "value": 0, "lots": ["1"]}}
		wo_map = {"FXL062": {"orders": 3, "kg": 4000.0}}

		rows, totals = summarise(projects, so_map, wo_map)

		self.assertEqual(rows[0]["wo_mt"], 4.0)
		self.assertEqual(rows[0]["wo_count"], 3)
		# issued is a subset of released: it never reduces the balance
		self.assertEqual(rows[0]["balance_mt"], 0.0)
		self.assertEqual(totals["wo_mt"], 4.0)

	def test_project_with_nothing_released_or_issued(self):
		rows, totals = summarise([project("FXL058", 1.19, status="Completed")], {}, {})

		self.assertEqual(rows[0]["so_mt"], 0.0)
		self.assertEqual(rows[0]["wo_mt"], 0.0)
		self.assertEqual(rows[0]["balance_mt"], 1.19)
		self.assertEqual(totals["released_pct"], 0.0)
		self.assertEqual(totals["so_count"], 0)

	def test_rows_are_rounded_before_totalling_so_the_column_adds_up(self):
		projects = [project("A", 1.0), project("B", 2.0)]
		so_map = {
			"A": {"orders": 1, "kg": 333.335, "value": 0, "lots": []},
			"B": {"orders": 1, "kg": 333.335, "value": 0, "lots": []},
		}

		rows, totals = summarise(projects, so_map, {})

		self.assertEqual([r["so_mt"] for r in rows], [0.33, 0.33])
		self.assertEqual(totals["so_mt"], 0.66)

	def test_balance_never_goes_negative_when_a_lot_over_releases(self):
		rows, _ = summarise([project("FXL057", 22.7)], {"FXL057": {"orders": 1, "kg": 22703.21, "value": 0, "lots": ["1"]}}, {})
		self.assertEqual(rows[0]["so_mt"], 22.7)
		self.assertEqual(rows[0]["balance_mt"], 0.0)

		rows, _ = summarise([project("X", 1.0)], {"X": {"orders": 1, "kg": 1500.0, "value": 0, "lots": []}}, {})
		self.assertEqual(rows[0]["balance_mt"], 0.0)

	def test_missing_numeric_fields_do_not_crash(self):
		projects = [{"name": "FXL999", "project_name": None, "customer": None, "status": None, "fxl_order_qty_mt": None}]

		rows, totals = summarise(projects, {"FXL999": {"orders": 0, "kg": None, "value": None, "lots": []}}, {})

		self.assertEqual(rows[0]["order_mt"], 0.0)
		self.assertEqual(rows[0]["name"], "FXL999")
		self.assertEqual(totals["order_mt"], 0.0)
		self.assertEqual(totals["released_pct"], 0.0)


class TestGetOverview(unittest.TestCase):
	"""The whole response, with frappe.db faked: filters, ordering and the payload keys."""

	def setUp(self):
		from fxl_erp.fxl_erp.page.project_tonnage import project_tonnage as pt

		self.pt = pt
		self._saved = {k: getattr(pt.frappe, k, None) for k in ("get_all", "db", "log_error", "get_traceback")}
		self._had = {k: hasattr(pt.frappe, k) for k in self._saved}

		projects = [
			project("FXL029", 10.69, customer="Takraf India Private Limited", end="2026-09-30"),
			project("FXL033", 1000.0, customer="Mundra Petrochem Limited", end="2026-10-31"),
			project(
				"FXL058",
				1.19,
				project_name="Nippon Steel Handrails CDQ1 - 1.19MT",
				customer="Nippon Steel Engineering India Private Limited",
				status="Completed",
				end="2026-11-02",
			),
		]

		def fake_get_all(doctype, **kwargs):
			self.assert_filter_doc = kwargs.get("filters")
			return projects

		class FakeDB:
			def sql(self, query, values=None, as_dict=False):
				if "tabSales Order Item" in query:
					return [{"project": "FXL029", "orders": 1, "kg": 10693.5, "value": 1722169.29, "lots": "1"}]
				if "tabWork Order" in query:
					return []
				return []

			def count(self, doctype):
				return 0

			def get_default(self, key):
				return "INR"

		pt.frappe.get_all = fake_get_all
		pt.frappe.db = FakeDB()
		pt.frappe.log_error = lambda **kwargs: None
		pt.frappe.get_traceback = lambda: ""

	def tearDown(self):
		for key, value in self._saved.items():
			if self._had[key]:
				setattr(self.pt.frappe, key, value)
			elif hasattr(self.pt.frappe, key):
				delattr(self.pt.frappe, key)

	def test_payload_shape_and_order(self):
		out = self.pt.get_overview()

		self.assertEqual(
			sorted(out.keys()),
			sorted(["rows", "totals", "as_of", "currency", "basis", "warnings", "considered", "work_orders_on_site"]),
		)
		# biggest tonnage first, whatever order the database handed them in
		self.assertEqual([r["id"] for r in out["rows"]], ["FXL033", "FXL029", "FXL058"])
		self.assertEqual(out["totals"]["order_mt"], 1011.88)
		self.assertEqual(out["totals"]["so_mt"], 10.69)
		self.assertEqual(out["currency"], "INR")
		self.assertEqual(out["warnings"], [])

	def test_search_filters_id_and_name(self):
		self.assertEqual([r["id"] for r in self.pt.get_overview({"search": "fxl033"})["rows"]], ["FXL033"])
		out = self.pt.get_overview({"search": "nippon"})
		self.assertEqual([r["id"] for r in out["rows"]], ["FXL058"])
		self.assertEqual(out["considered"], 3)
		self.assertEqual(out["totals"]["projects"], 1)

	def test_only_lots_drops_projects_without_a_sales_order(self):
		out = self.pt.get_overview({"only_lots": 1})
		self.assertEqual([r["id"] for r in out["rows"]], ["FXL029"])
		self.assertEqual(out["totals"]["lots"], 1)

	def test_filters_are_pushed_to_the_project_query(self):
		self.pt.get_overview({"customer": "Mundra Petrochem Limited", "status": "Open", "from_date": "2026-10-01", "to_date": "2026-10-31"})
		self.assertEqual(
			self.assert_filter_doc,
			[
				["customer", "=", "Mundra Petrochem Limited"],
				["status", "=", "Open"],
				["expected_end_date", ">=", "2026-10-01"],
				["expected_end_date", "<=", "2026-10-31"],
			],
		)


class TestWorkOrderBasis(unittest.TestCase):
	"""kg per unit comes from the BOM; a Kg-stock item is taken at face value."""

	def test_bom_kg_per_unit_divides_by_bom_quantity(self):
		from fxl_erp.fxl_erp.page.project_tonnage import project_tonnage as pt

		calls = {}

		class DB:
			def sql(self, query, values=None, as_dict=False):
				calls["values"] = values
				return [
					{"bom": "BOM-A-001", "quantity": 2, "kg": 3000.0},
					{"bom": "BOM-B-001", "quantity": 1, "kg": 706.5},
				]

		had_db = hasattr(pt.frappe, "db")
		original_db = getattr(pt.frappe, "db", None)
		pt.frappe.db = DB()
		try:
			per_unit = pt._bom_kg_per_unit(("BOM-A-001", "BOM-B-001"))
		finally:
			if had_db:
				pt.frappe.db = original_db
			else:
				del pt.frappe.db

		self.assertEqual(per_unit["BOM-A-001"], 1500.0)
		self.assertEqual(per_unit["BOM-B-001"], 706.5)
		self.assertEqual(calls["values"]["boms"], ("BOM-A-001", "BOM-B-001"))


if __name__ == "__main__":
	unittest.main()
