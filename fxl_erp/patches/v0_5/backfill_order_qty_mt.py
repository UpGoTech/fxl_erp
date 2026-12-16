"""Backfill fxl_order_qty_mt on existing Projects.

0.8.0 adds the stored, read-only "Order Qty (MT)" field that the Project list view
shows instead of the raw Order Qty (which mixes KG and MT). Existing projects were
saved before the validate hook that fills the field existed, so compute it here.

Called from two places:
  * `patches.txt` [post_model_sync] - for a site that already had the column;
  * the `after_migrate` hook in hooks.py - the only place that runs *after*
    `sync_fixtures()`, which is where the Custom Field (and its column) is created.
    post_model_sync patches run before fixtures, so this function is guarded and
    simply returns there until the column exists.

Idempotent: it writes only rows whose stored MT value disagrees with the computed one,
and never touches `modified`.
"""

import frappe
from frappe.utils import flt

KG_PER_MT = 1000


def execute():
	if not frappe.db.has_column("Project", "fxl_order_qty_mt"):
		return

	fields = ["name", "fxl_order_qty", "fxl_order_uom", "fxl_order_qty_mt"]
	for row in frappe.db.get_all("Project", fields=fields):
		quantity = flt(row.get("fxl_order_qty"))
		if (row.get("fxl_order_uom") or "KG").upper() == "MT":
			quantity *= KG_PER_MT
		quantity_mt = round(quantity / KG_PER_MT, 3)
		if flt(row.get("fxl_order_qty_mt")) == quantity_mt:
			continue
		frappe.db.set_value("Project", row.get("name"), "fxl_order_qty_mt", quantity_mt, update_modified=False)
