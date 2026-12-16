"""Undo the 0.3.0 layout fields.

0.3.0 added these Custom Fields and 0.3.0 is now reverted in code. A revert restores
the files, but fixtures only import — they never delete — so the rows created on any
site that already migrated 0.3.0 would stay behind and keep rendering (stray column
breaks and a stray Total field), leaving the form broken in a new way.

delete_custom_fields() only acts on records that exist, so this is a no-op on a site
that never ran 0.3.0 and is safe to re-run.
"""

from frappe.custom.doctype.custom_field.custom_field import delete_custom_fields

FIELDS = [
	"fxl_cb_row1",
	"fxl_cb_row3a",
	"fxl_cb_row3b",
	"fxl_cb_row3c",
	"fxl_cb_row4a",
	"fxl_cb_row4b",
	"fxl_cb_row5",
	"fxl_total_order_value",
]


def execute():
	delete_custom_fields({"Project": FIELDS})
