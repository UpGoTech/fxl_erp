"""Mark existing items that are dimensional steel.

Runs from `after_migrate`, not from `patches.txt`: the flags live in Custom Fields that
are only created when the fixtures are synced, and fixtures are imported *after* the
[post_model_sync] patches. Idempotent — it only touches rows whose value disagrees.
"""

import frappe

DIMENSIONAL_FORMS = ("Plate", "Section")


def execute():
	if not frappe.db.has_column("Item", "fxl_material_form"):
		return 0

	items = frappe.get_all(
		"Item",
		filters={
			"fxl_material_form": ("in", DIMENSIONAL_FORMS),
			"fxl_dimensional": ("!=", 1),
		},
		pluck="name",
		limit_page_length=0,
	)

	for name in items:
		frappe.db.set_value("Item", name, "fxl_dimensional", 1, update_modified=False)

	if items:
		frappe.db.commit()

	return len(items)
