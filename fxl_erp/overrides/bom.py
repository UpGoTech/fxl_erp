"""Painting area on the BOM.

Wired through ``doc_events`` (see hooks.py) because BOM belongs to ERPNext.

What lands where:

* every BOM Item row gets ``fxl_area_per_unit`` (the item coefficient, fetched once
  and editable for the exception) and ``fxl_area_total`` = qty × coefficient, so any
  header total can be audited line by line;
* the BOM header gets ``fxl_paint_area_m2`` (sum of the rows) and ``fxl_area_per_mt``,
  the sanity figure — a chute at 60 m²/MT means a coefficient is wrong.

A sub-assembly line contributes its own BOM's area per unit, never that BOM's total:
the child total already includes its quantity, and multiplying it by the parent's
line quantity would double count.
"""

import frappe
from frappe.utils import flt

from fxl_erp.overrides.paint import area_per_mt, line_area, round_area
from fxl_erp.overrides.paint_data import area_per_unit_for_item, is_subassembly_row, item_profiles


def validate(doc, method=None):
	sync_line_areas(doc)
	compute_header(doc)


def sync_line_areas(doc):
	"""Fill each line's coefficient and area; never overwrite a manual coefficient."""
	rows = doc.get("items") or []
	profiles = item_profiles([row.item_code for row in rows])

	for row in rows:
		profile = profiles.get(row.item_code) or {}

		if not flt(row.get("fxl_area_per_unit")):
			if is_subassembly_row(row, profile):
				area_per_unit, _source = area_per_unit_for_item(row.item_code, profile)
			else:
				area_per_unit = flt(profile.get("fxl_area_per_unit"))
			row.fxl_area_per_unit = area_per_unit

		row.fxl_area_total = line_area(row.get("stock_qty") or row.get("qty"), row.fxl_area_per_unit)


def compute_header(doc):
	"""Total painted area and its intensity per tonne of finished good."""
	rows = doc.get("items") or []
	total = sum(flt(row.fxl_area_total) for row in rows)

	doc.fxl_paint_area_m2 = round_area(total)
	doc.fxl_area_per_mt = round_area(area_per_mt(doc.fxl_paint_area_m2, finished_weight_kg(doc)))


def finished_weight_kg(doc):
	"""Weight of one BOM quantity of the finished good, from the Item master."""
	if not doc.get("item"):
		return 0.0

	weight_per_unit = flt(frappe.db.get_value("Item", doc.item, "weight_per_unit"))
	return weight_per_unit * flt(doc.get("quantity"))
