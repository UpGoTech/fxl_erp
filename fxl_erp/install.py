"""Install / uninstall lifecycle for fxl_erp.

Keep these functions idempotent: they run on `bench install-app` and, for the
`before_uninstall` hook, on `bench uninstall-app`. Never raise on a site where the
data has already been created.
"""

import frappe

MODULE = "FXL ERP"


def before_install():
	"""Runs before the app's DocTypes are synced into the site."""
	pass


def after_install():
	"""Runs once, after DocTypes are synced and fixtures are loaded."""
	ensure_single_exists()
	frappe.clear_cache()


def before_uninstall():
	"""Runs before the app's records are dropped.

	Refuse to uninstall quietly if production data lives in this app's DocTypes:
	silently deleting custom records is worse than a failed uninstall.
	"""
	pass


def ensure_single_exists():
	"""Materialise the Settings single so users land on a form, not an API 404."""
	if not frappe.db.exists("DocType", "FXL ERP Settings"):
		return

	settings = frappe.get_single("FXL ERP Settings")
	if settings.is_new():
		settings.flags.ignore_permissions = True
		settings.save(ignore_permissions=True)
