# App metadata
# ------------
app_name = "fxl_erp"
app_title = "FXL ERP"
app_publisher = "UpGo Technologies"
app_description = "Customisations and configuration for FabriXcel's ERPNext v16"
app_email = "sandeep@fabrixcel.com"
app_license = "mit"

from fxl_erp import __version__  # noqa: E402  (used by app_include_js below)

# Apps
# ----
# fxl_erp is a companion app to ERPNext, not a standalone product: it extends an
# existing ERPNext v16 site. `required_apps` makes bench refuse an install on a
# site without erpnext, which also pins the install order.
required_apps = ["erpnext"]

# Installation
# ------------
before_install = "fxl_erp.install.before_install"
after_install = "fxl_erp.install.after_install"
before_migrate = "fxl_erp.install.before_migrate"
before_uninstall = "fxl_erp.install.before_uninstall"
after_migrate = "fxl_erp.install.after_migrate"

# Fixtures — configuration that is data, not code
# -----------------------------------------------
# Custom Fields, Property Setters, Client/Server Scripts and the like are rows in
# the database. Committing them as fixtures is what makes `git pull` +
# `bench migrate` reproduce the configuration on another site.
#
# Every fixture is scoped to this app's module ("FXL ERP") so that migrating never
# overwrites records owned by another app or hand-made on the site.
fixtures = [
	# Roles this app owns by name. Code-created in fxl_erp/setup.py so they exist
	# before doctype sync; the fixture also captures any FXL* role added in Desk.
	{"doctype": "Role", "filters": [["role_name", "like", "FXL%"]]},
	{"doctype": "Custom Field", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Property Setter", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Client Script", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Server Script", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Print Format", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Notification", "filters": [["module", "=", "FXL ERP"]]},
	{"doctype": "Report", "filters": [["module", "=", "FXL ERP"]]},
	# List View Settings carries the default columns and widths of a list, but it has
	# no `module` field, so it is scoped by the record name (one record per DocType).
	{"doctype": "List View Settings", "filters": [["name", "in", ["Project", "Batch"]]]},
	# NO Item Group fixture, deliberately. `import_doc()` deletes and re-inserts an
	# existing row (`delete_old_doc()` -> `frappe.delete_doc(..., force=1,
	# for_reload=True)`, which skips `NestedSet.on_trash`), so on a tree doctype every
	# migrate drops a node, leaves its children pointing at a missing parent and
	# drifts lft/rgt. The steel tree is created by
	# `fxl_erp.master_data.ensure_item_group_tree()` from `after_migrate` instead.
	# Workflow is an ERPNext doctype and has no `module` field, so it is scoped by
	# the naming convention instead: every workflow this app owns is named "FXL ...".
	{"doctype": "Workflow", "filters": [["workflow_name", "like", "FXL%"]]},
]

# Document Events
# ---------------
doc_events = {
	# Every document in the system: a steel item on any child row must carry its
	# dimensions before the document is saved. Frappe merges the "*" hooks with the
	# per-doctype ones (document.py::run_method), so this needs no per-doctype wiring.
	"*": {"validate": "fxl_erp.overrides.steel.validate_any_document"},
	"Project": {
		"validate": "fxl_erp.overrides.project.validate",
	},
	"Item": {
		"validate": "fxl_erp.overrides.steel.validate_item",
	},
	"Batch": {
		"validate": "fxl_erp.overrides.steel.validate_batch",
	},
	"Sales Order": {
		"validate": [
			"fxl_erp.overrides.sales_order.validate",
			"fxl_erp.overrides.steel.validate_steel",
		],
	},
	"BOM": {
		"validate": [
			"fxl_erp.overrides.bom.validate",
			"fxl_erp.overrides.steel.validate_steel",
		],
		"on_submit": "fxl_erp.overrides.bom.on_submit",
	},
	"BOM Creator": {
		"validate": [
			"fxl_erp.overrides.free_issue.fill_missing_weights",
			"fxl_erp.overrides.bom_creator.validate",
			"fxl_erp.overrides.steel.validate_steel",
		],
		"on_submit": "fxl_erp.overrides.bom_creator.on_submit",
		"on_update_after_submit": "fxl_erp.overrides.bom_creator.on_update_after_submit",
		"on_cancel": "fxl_erp.overrides.bom_creator.on_cancel",
	},
	# Dimensional steel: the same row rule on every document in the chain, so a plate
	# cannot move without its length, width, piece count and batch.
	"Material Request": {"validate": "fxl_erp.overrides.steel.validate_steel"},
	"Purchase Order": {"validate": "fxl_erp.overrides.steel.validate_steel"},
	"Purchase Receipt": {"validate": "fxl_erp.overrides.steel.validate_steel"},
	"Purchase Invoice": {"validate": "fxl_erp.overrides.steel.validate_steel"},
	"Stock Entry": {
		"before_validate": "fxl_erp.overrides.stock_entry.carry_cut_sizes",
		"validate": "fxl_erp.overrides.steel.validate_steel",
	},
	"Delivery Note": {"validate": "fxl_erp.overrides.steel.validate_steel"},
	"Sales Invoice": {"validate": "fxl_erp.overrides.steel.validate_steel"},
}

# Desk-wide JavaScript
# --------------------
# Loaded on every desk page rather than per doctype. The per-doctype `doctype_js`
# mapping was not reaching the BOM Creator form, so the dimensions entry point never
# appeared; a global include is loaded by the desk bundle itself and cannot be missed.
# The file registers its own form and child-row handlers.
# The version is part of the URL: /assets is served with a one-year cache header, so a
# fixed path keeps an old script in the browser long after a rebuild.
app_include_js = f"/assets/fxl_erp/js/fxl_erp.js?v={__version__}"

# Document-level JS (paths are relative to the app's public folder)
# -----------------------------------------------------------------
doctype_js = {
	"Project": "public/js/project.js",
}
doctype_list_js = {"Project": "public/js/project_list.js"}

# Scheduled Tasks
# ---------------
# scheduler_events = {
# 	"daily": ["fxl_erp.tasks.daily"],
# }

# Extend DocType Class
# --------------------
# Preferred over doc_events when the logic belongs to the document itself.
extend_doctype_class = {
	# BOM Creator: write one BOM line per cut size instead of one per item+UOM
	"BOM Creator": "fxl_erp.overrides.bom_plan.FXLBOMCreator",
	# Work Order: required items are the BOM's cuts, not its consolidated materials
	"Work Order": "fxl_erp.overrides.work_order.FXLWorkOrder",
}

# Overriding Methods
# ------------------
# override_whitelisted_methods = {
# 	"erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice": "fxl_erp.overrides.sales_order.make_sales_invoice",
# }

# Jinja
# -----
# jinja = {
# 	"methods": "fxl_erp.utils.jinja_methods",
# 	"filters": "fxl_erp.utils.jinja_filters",
# }

# Includes in <head>
# -----------------
# app_include_css = "/assets/fxl_erp/css/fxl_erp.css"

# Document-level JS/CSS (paths are relative to the app's public folder)
# doctype_js = {"Sales Order": "public/js/sales_order.js"}
# doctype_list_js = {"Sales Order": "public/js/sales_order_list.js"}

# Permissions
# -----------
# permission_query_conditions = {
# 	"Sales Order": "fxl_erp.overrides.sales_order.get_permission_query_conditions",
# }
# has_permission = {
# 	"Sales Order": "fxl_erp.overrides.sales_order.has_permission",
# }
