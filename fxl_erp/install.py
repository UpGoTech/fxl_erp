"""Install / uninstall lifecycle for fxl_erp.

Keep these functions idempotent: they run on `bench install-app` and, for the
`before_uninstall` hook, on `bench uninstall-app`. Never raise on a site where the
data has already been created.

Do NOT load this app's own documents from `after_install`. Frappe resolves a
DocType controller through `frappe.local.module_app`, built at process start from
the apps installed *then*. During the install run fxl_erp is not in that map, so
`frappe.get_single(...)` / `frappe.get_doc(...)` on a doctype owned by fxl_erp
fails with a bare `ImportError: <DocType>` and aborts the install. Use
`frappe.db.*` if a value must be seeded, or rely on field defaults.
"""

import frappe

from fxl_erp.setup import ensure_roles

MODULE = "FXL ERP"


def before_install():
	"""Runs before the app's DocTypes are synced into the site.

	Custom roles must exist before doctype sync, since permission rows in the
	doctype JSON reference them by name.
	"""
	ensure_roles()


def before_migrate():
	"""Runs before `sync_all()` on every `bench migrate` (wired in hooks.py).

	Same reason as before_install: on a site where the app is already installed and
	a role was added to `fxl_erp.setup.ROLES` afterwards, the role must exist before
	the doctype's permission rows are validated.
	"""
	ensure_roles()


def after_install():
	"""Runs once, after DocTypes are synced and fixtures are loaded.

	Singles need no seeding: field defaults (enabled = 1) are applied from the
	doctype JSON the first time the form is opened. The steel Item Group tree is
	created here as well, so a fresh site has it before its first `migrate`.
	"""
	from fxl_erp.master_data import ensure_item_group_tree

	ensure_item_group_tree()
	frappe.clear_cache()


def before_uninstall():
	"""Runs before the app's records are dropped.

	Refuse to uninstall quietly if production data lives in this app's DocTypes:
	silently deleting custom records is worse than a failed uninstall.
	"""
	pass


def after_migrate():
	"""Runs at the very end of `bench migrate`, after `sync_fixtures()`.

	Fixtures are synced *after* the [post_model_sync] patches, so a patch cannot see a
	column that this app creates as a Custom Field fixture. Backfills that depend on
	such a column belong here: the hook is idempotent and cheap (it only writes rows
	whose value disagrees).
	"""
	from fxl_erp.master_data import ensure_item_group_tree
	from fxl_erp.patches.v0_5.backfill_order_qty_mt import execute as backfill_order_qty_mt
	from fxl_erp.patches.v0_11.backfill_dimensional_items import (
		execute as backfill_dimensional_items,
	)

	backfill_order_qty_mt()
	backfill_dimensional_items()
	# The steel tree is code, not a fixture (see fxl_erp/master_data.py): fixtures
	# delete and re-insert a row that already exists, which wrecks a tree doctype.
	ensure_item_group_tree()
	sync_reports()
	sync_pages()


def sync_reports():
	"""Import this app's standard reports from their files.

	Reports are ordinary files under ``<module>/report/<scrub(name)>/<scrub(name)>.json``,
	and ``bench migrate`` is supposed to pick them up on its module walk. On a site without
	developer mode that walk has silently left them out, so the file — which stays the
	source — is imported here explicitly. ``force`` because the timestamp rule would skip a
	report whose JSON was edited without touching ``modified``.

	The folder is resolved through ``frappe.get_module_path``, never joined by hand: a
	module's directory is the app package *plus the module name* (``fxl_erp.fxl_erp``), and
	placing a report one level up makes it unimportable at run time — the report then fails
	with ``ModuleNotFoundError: No module named 'fxl_erp.fxl_erp.report'``.

	``frappe.flags.in_import`` is what lets a standard report be saved at all: the Report
	controller refuses to create one unless it is running inside install/migrate/patch/import.
	"""
	import glob
	import os

	from frappe.modules.import_file import import_file_by_path

	previous = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		report_folder = os.path.join(frappe.get_module_path("FXL ERP"), "report")
		for path in sorted(glob.glob(os.path.join(report_folder, "*", "*.json"))):
			import_file_by_path(path, force=True, ignore_version=True)
	finally:
		frappe.flags.in_import = previous


def sync_pages():
	"""Import this app's standard Pages from their files.

	Same story as ``sync_reports``: the ``page/<name>/<name>.json`` row is what gives the
	route ``/app/<name>`` something to resolve, and the module walk that is supposed to
	create it silently skips it on a site without developer mode. Only the JSON is
	imported here — the page's ``.js`` and ``.css`` stay files and are read on every page
	load by ``Page.load_assets()``, so editing them needs no migrate at all.

	The Page controller refuses a new record outside developer mode, but
	``import_file_by_path`` runs with ``ignore_validate``, which is exactly how ERPNext's
	own standard pages land on a site that never had developer mode on.
	"""
	import glob
	import os

	from frappe.modules.import_file import import_file_by_path

	previous = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		page_folder = os.path.join(frappe.get_module_path("FXL ERP"), "page")
		for path in sorted(glob.glob(os.path.join(page_folder, "*", "*.json"))):
			import_file_by_path(path, force=True, ignore_version=True)
	finally:
		frappe.flags.in_import = previous
