"""Order-value and milestone arithmetic for the Project doctype.

The Project DocType belongs to ERPNext, so this is wired through `doc_events`
(see hooks.py) rather than by patching the framework.
"""

import frappe
from frappe.utils import flt

# Rate is quoted per KG, so quantities in MT must be converted before multiplying.
KG_PER_MT = 1000
DEFAULT_NAMING_SERIES = "FXL.###"


def validate(doc, method=None):
	"""Compute order value, GST amount and milestone amounts; check the schedule."""
	ensure_company(doc)
	ensure_naming_series(doc)
	compute_qty_mt(doc)
	compute_amounts(doc)
	validate_milestones(doc)


def ensure_company(doc):
	"""Project.company drives currency and cost center.

	The field is hidden on this single-company site, so a new project takes the
	site's configured default instead of shipping a hardcoded company name in the app.
	"""
	if doc.get("company"):
		return

	doc.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
		"Global Defaults", "default_company"
	)


def ensure_naming_series(doc):
	"""Project auto-names from `naming_series`; never leave it empty.

	The field's options are changed to FXL.### by a Property Setter fixture, so this
	only backstops a doc created by import or script that skips the field default.
	"""
	if not doc.get("naming_series"):
		doc.naming_series = DEFAULT_NAMING_SERIES


def quantity_in_kg(doc):
	"""Return the order quantity normalised to KG (the rate's unit)."""
	quantity = flt(doc.get("fxl_order_qty"))
	if (doc.get("fxl_order_uom") or "KG").upper() == "MT":
		quantity *= KG_PER_MT
	return quantity


def quantity_in_mt(doc):
	"""Order quantity always in MT, whatever unit it was entered in."""
	return round(quantity_in_kg(doc) / KG_PER_MT, 2)


def compute_qty_mt(doc):
	"""Store the order quantity in MT for the list view column.

	The list view mixes projects quoted in KG and in MT; showing `fxl_order_qty`
	there is ambiguous. This read-only field is what the Project list displays
	(see fixtures/list_view_settings.json), so it is always MT.
	"""
	doc.fxl_order_qty_mt = quantity_in_mt(doc)


def compute_amounts(doc):
	"""Order value, GST and the gross total.

	Milestone amounts stay a share of the order value (ex-GST), which is how the payment
	schedule is agreed; the GST rides on the invoice, not on the milestone split.
	"""
	order_value = round(quantity_in_kg(doc) * flt(doc.get("fxl_rate_per_kg")), 2)
	gst_amount = round(order_value * flt(doc.get("fxl_gst_rate")) / 100, 2)

	doc.fxl_order_value = order_value
	doc.fxl_gst_amount = gst_amount
	doc.fxl_total_order_value = round(order_value + gst_amount, 2)

	for milestone in doc.get("fxl_payment_milestones") or []:
		milestone.amount = round(order_value * flt(milestone.percentage) / 100, 2)


def validate_milestones(doc):
	"""A payment schedule cannot bill more than the order."""
	total = sum(flt(m.percentage) for m in doc.get("fxl_payment_milestones") or [])
	if total > 100:
		frappe.throw(
			frappe._("Payment milestones total {0}%; they cannot exceed 100%.").format(total)
		)
