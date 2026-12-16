"""Backfill fxl_order_qty_mt on existing Projects.

0.8.0 adds the stored, read-only "Order Qty (MT)" field that the Project list view
shows instead of the raw Order Qty (which mixes KG and MT). Existing projects were
saved before the validate hook that fills the field existed, so compute it once here.

Guarded and idempotent: a no-op if the column is absent (patch ordering) and safe to
re-run, since it only writes the value it computes from fxl_order_qty / fxl_order_uom.
"""

import frappe
from frappe.utils import flt

KG_PER_MT = 1000


def execute():
	if not frappe.db.has_column("Project", "fxl_order_qty_mt"):
		return

	for row in frappe.db.get_all("Project", fields=["name", "fxl_order_qty", "fxl_order_uom"]):
		quantity = flt(row.get("fxl_order_qty"))
		if (row.get("fxl_order_uom") or "KG").upper() == "MT":
			quantity *= KG_PER_MT
		frappe.db.set_value(
			"Project", row.get("name"), "fxl_order_qty_mt", round(quantity / KG_PER_MT, 3), update_modified=False
		)
