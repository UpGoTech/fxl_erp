"""Site bootstrap that must run *before* doctypes are synced.

`before_migrate` (frappe/migrate.py::pre_schema_updates) runs ahead of
`sync_all()`, which is where doctype JSON is read. Anything a doctype's JSON
depends on — custom roles referenced by its permission rows — therefore has to be
created here, not in a fixture: fixtures are imported *after* the doctype sync.
"""

import frappe

# Roles owned by this app. A role named here is created on every install and
# migrate, before doctype sync, so a permission row referencing it is never
# orphaned. Roles added in Desk are captured by the `Role` fixture in hooks.py.
ROLES: tuple[str, ...] = ()


def ensure_roles(roles: tuple[str, ...] = ROLES) -> list[str]:
	"""Create any of the app's roles that are missing. Idempotent, non-raising."""
	created = []
	for role in roles:
		if frappe.db.exists("Role", role):
			continue

		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": role,
				"desk_access": 1,
			}
		).insert(ignore_permissions=True, ignore_if_duplicate=True)
		created.append(role)

	if created:
		# Role existence is cached; stale cache would make a fresh role read as missing.
		frappe.clear_cache()

	return created
