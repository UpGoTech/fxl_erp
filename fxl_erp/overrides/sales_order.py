"""Sales Order: one project per order, drawing-release lot, per-line paint area.

Wired through ``doc_events`` (see hooks.py).

The commercial chain on this site is PO → Project → **many** Sales Orders, one per
drawing-release lot (a 650 MT job is released in 50 MT and 30 MT lots, each lot when
its drawings arrive). A Sales Order never spans projects, so the header ``project``
is authoritative and the line copies it: ERPNext leaves the line's own ``project``
optional, and a Delivery Note or Sales Invoice built from a line without it drops
the revenue out of the project's totals.
"""

import frappe
from frappe.utils import flt

from fxl_erp.overrides.paint import line_area, round_area
from fxl_erp.overrides.paint_data import area_per_unit_for_item, item_profiles


def validate(doc, method=None):
	sync_row_project(doc)
	set_lot_no(doc)
	sync_rows(doc)


def sync_row_project(doc):
	"""The header project is the only project this order may point at."""
	project = doc.get("project")
	if not project:
		return
	for row in doc.get("items") or []:
		if row.get("project") != project:
			row.project = project


def set_lot_no(doc):
	"""Number the lot within its project, once.

	Filled only when empty so that an amended order keeps the lot number it was
	released under — the lot, not the Sales Order name, is what stays stable across
	an amendment. Cancelled orders still count, so a number is never reused.
	"""
	if doc.get("fxl_lot_no") or not doc.get("project"):
		return

	existing = frappe.get_all(
		"Sales Order",
		filters={"project": doc.project, "name": ["!=", doc.name or ""]},
		pluck="fxl_lot_no",
		limit_page_length=0,
	)
	numbers = [int(value) for value in existing if str(value or "").strip().isdigit()]
	doc.fxl_lot_no = str(max(numbers) + 1 if numbers else 1)


def sync_rows(doc):
	"""Copy the drawing identity onto the line and compute its painted area."""
	rows = doc.get("items") or []
	profiles = item_profiles([row.item_code for row in rows])

	for row in rows:
		profile = profiles.get(row.item_code) or {}

		if not row.get("fxl_drawing_no"):
			row.fxl_drawing_no = profile.get("fxl_drawing_no")
		if not row.get("fxl_drawing_rev"):
			row.fxl_drawing_rev = profile.get("fxl_drawing_rev")

		if not flt(profile.get("fxl_is_paintable", 1)):
			row.fxl_paint_area_m2 = 0.0
			continue

		area_per_unit, _source = area_per_unit_for_item(row.item_code, profile)
		row.fxl_paint_area_m2 = round_area(line_area(row.get("qty"), area_per_unit))
