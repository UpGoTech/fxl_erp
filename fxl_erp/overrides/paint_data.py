"""Item and BOM lookups that feed the painting arithmetic.

Kept apart from ``fxl_erp.overrides.paint`` so that the arithmetic stays importable
without a site, while everything that touches the database lives here.

The rule these helpers implement: a **fabricated** item's painted area per piece
comes from its own BOM, because the BOM is where the materials and therefore the
surface actually are. Only an item without a BOM falls back to the coefficient
stored on the item itself.
"""

import frappe
from frappe.utils import flt

ITEM_PROFILE_FIELDS = [
	"name",
	"fxl_area_per_unit",
	"fxl_is_paintable",
	"fxl_drawing_no",
	"fxl_drawing_rev",
	"weight_per_unit",
	"default_bom",
	# The report splits plate (bought by m²) from section (bought by m), so the material
	# form has to travel with the profile.
	"fxl_material_form",
	"fxl_thickness_mm",
	"fxl_kg_per_m",
	"fxl_kg_per_m2",
]


def item_profiles(item_codes):
	"""Fetch the paint-relevant fields for many items in one query.

	Returns ``{item_code: row}``. Missing items are simply absent from the dict, so
	callers must treat a lookup miss as "no coefficient" rather than as an error.
	"""
	codes = sorted({code for code in item_codes or [] if code})
	if not codes:
		return {}

	# A single get_all per document keeps a 100-line BOM at one query instead of 100.
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", codes]},
		fields=ITEM_PROFILE_FIELDS,
		limit_page_length=0,
	)
	return {row["name"]: row for row in rows}


def bom_area_per_unit(bom_name):
	"""Painted area of one unit of a BOM's finished good."""
	if not bom_name:
		return 0.0

	row = frappe.db.get_value("BOM", bom_name, ["fxl_paint_area_m2", "quantity"], as_dict=True)
	if not row:
		return 0.0

	quantity = flt(row.quantity) or 1.0
	return flt(row.fxl_paint_area_m2) / quantity


def is_subassembly_row(row, profile=None):
	"""True when this BOM line is an assembly that has, or will have, its own BOM.

	Such a line must not contribute area at the parent level: its materials carry
	it. ``do_not_explode`` is the explicit opt-out an engineer sets when a stocked
	assembly is consumed whole and should be costed as a part.
	"""
	if row.get("bom_no"):
		return True
	if row.get("is_sub_assembly_item"):
		return True
	if row.get("do_not_explode"):
		return False

	profile = profile or {}
	return bool(profile.get("default_bom"))


def area_per_unit_for_item(item_code, profile=None):
	"""(area per unit, source) where source is 'bom' or 'item'."""
	profile = profile if profile is not None else item_profiles([item_code]).get(item_code, {})
	if not profile:
		return 0.0, "missing"

	default_bom = profile.get("default_bom")
	if default_bom:
		area = bom_area_per_unit(default_bom)
		if area:
			return area, "bom"

	return flt(profile.get("fxl_area_per_unit")), "item"
