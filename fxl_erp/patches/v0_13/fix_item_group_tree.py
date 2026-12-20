"""Repair the Item Group tree left behind by the old fixture import.

Two defects, both from one mechanism, both visible in the live tree:

  * `Raw Material` is `is_group = 0` while holding the whole steel subtree. The
    tree asks for `is_group as expandable` (`frappe/desk/treeview.py::
    _get_children`), so a leaf draws no expand toggle and every group below it is
    unreachable — the steel groups do not appear at all.
  * `lft`/`rgt` no longer agree with `parent_item_group`: several grade groups sit
    outside their parent's window, with a block of unused numbers in between.

The second is the fixture's doing: `import_doc()` deletes and re-inserts a row that
already exists (`frappe.delete_doc(..., force=1, for_reload=True)`, which skips
`NestedSet.on_trash`), so every migrate that carried the Item Group fixture moved a
node without moving its children. The tree is read by `parent_item_group`, so
rebuilding from that field restores it.

Idempotent: writes only flags that disagree, and rebuild is a pure recomputation.
The fixture is gone in the same release (see `fxl_erp.master_data`), so this cannot
recur.
"""

import frappe
from frappe.utils.nestedset import rebuild_tree


def execute():
	if not frappe.db.exists("DocType", "Item Group"):
		return

	# A node that holds children must be a group, or the tree cannot descend into it.
	# `NestedSet.validate_ledger` says the same; Item Group just never calls it.
	parents = set(
		frappe.get_all(
			"Item Group",
			filters={"is_group": 0, "parent_item_group": ("!=", "")},
			pluck="parent_item_group",
			limit_page_length=0,
		)
	)
	for name in parents:
		frappe.db.set_value("Item Group", name, "is_group", 1, update_modified=False)

	rebuild_tree("Item Group")
	frappe.clear_cache(doctype="Item Group")
