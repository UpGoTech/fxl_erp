"""Master data the app owns, created by code instead of by fixtures.

`sync_fixtures()` imports each row through `frappe.modules.import_file.import_doc`,
which **deletes an existing row and re-inserts it**: `delete_old_doc()` calls
`frappe.delete_doc(..., force=1, for_reload=True)`, and `for_reload` skips
`NestedSet.on_trash` and deletes permanently. On a tree DocType that is
destructive — the node's row disappears, its children keep a `parent_item_group`
that no longer exists, and the re-insert lands at a fresh position — so an Item
Group fixture leaked nested-set damage into every `bench migrate`.

The tree is therefore created here: insert only what is missing, never delete,
never re-parent. `NestedSet.on_update` places each new node correctly, and a node
that holds children is marked `is_group`, because the tree renders `is_group` as
"expandable" (`frappe/desk/treeview.py::_get_children` returns `is_group as
expandable`) and a leaf leaves everything below it unreachable.
"""

import frappe
from frappe.utils.nestedset import get_root_of

STEEL_ROOT = "Iron and Steel"

# (item group, parent, is_group) — parents before children.
TREE: tuple[tuple[str, str | None, int], ...] = (
	# ERPNext seeds "Raw Material" as a leaf (`install_fixtures.py`: is_group 0).
	# The steel tree hangs underneath it, so it has to be a group or nothing below
	# it can be opened in the tree view.
	("Raw Material", None, 1),
	(STEEL_ROOT, "Raw Material", 1),
	("Plates", STEEL_ROOT, 0),
	("ISA Rolled Sections", STEEL_ROOT, 0),
	("Steel Scrap", STEEL_ROOT, 0),
	("ISMB Rolled Sections", STEEL_ROOT, 0),
	("NPB Rolled Sections", STEEL_ROOT, 0),
	("UB Rolled Sections", STEEL_ROOT, 0),
	("UC Rolled Sections", STEEL_ROOT, 0),
	("ISMC Rolled Sections", STEEL_ROOT, 0),
	("ROD Rolled Sections", STEEL_ROOT, 0),
	("FLAT Rolled Sections", STEEL_ROOT, 0),
)

# The insert loop below relies on this order; catch a bad edit at import time
# rather than on a production migrate.
_seen: set[str] = set()
for _name, _parent, _is_group in TREE:
	if _parent and _parent not in _seen:
		raise ValueError(f"Item Group tree spec: {_name} comes before its parent {_parent}")
	_seen.add(_name)


def _root() -> str:
	"""The Item Group tree root — "All Item Groups" on a seeded site.

	Mirrors what ERPNext's own install does: `get_root_of("Item Group") or
	_("All Item Groups")`.
	"""
	return get_root_of("Item Group") or frappe._("All Item Groups")


def _ensure_root(name: str) -> None:
	"""Create the tree root when the site has none yet.

	A site that has not run ERPNext's setup wizard has no Item Group rows at all, and
	a child inserted with a parent that does not exist fails link validation — so the
	root goes first. `parent_item_group` stays empty: `Item Group.validate` only
	back-fills it when another root already exists.
	"""
	frappe.get_doc(
		{
			"doctype": "Item Group",
			"item_group_name": name,
			"parent_item_group": "",
			"is_group": 1,
		}
	).insert(ignore_permissions=True, ignore_if_duplicate=True)


def ensure_item_group_tree() -> list[str]:
	"""Create the steel tree's missing groups; flag parents that hold children.

	Idempotent and non-destructive: an existing group stays where it is (its
	`parent_item_group` is the user's choice, not ours) and only its `is_group`
	flag is corrected. Returns the names it created or repaired.
	"""
	changed = []
	root = _root()
	if not frappe.db.exists("Item Group", root):
		_ensure_root(root)
		changed.append(root)

	for name, parent, is_group in TREE:
		if frappe.db.exists("Item Group", name):
			if is_group and not frappe.db.get_value("Item Group", name, "is_group"):
				frappe.db.set_value("Item Group", name, "is_group", 1, update_modified=False)
				changed.append(name)
			continue

		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": name,
				"parent_item_group": parent or root,
				"is_group": is_group,
			}
		).insert(ignore_permissions=True, ignore_if_duplicate=True)
		changed.append(name)

	if changed:
		# the tree and each group's child list are cached per item group
		frappe.clear_cache(doctype="Item Group")

	return changed
