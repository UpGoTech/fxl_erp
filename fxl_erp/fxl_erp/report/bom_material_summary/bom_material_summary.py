"""One BOM, one page: material weight, paint area and the free-issue list.

Two things this report exists to stop happening by hand:

* weight grouped by item — how much 8 mm plate, how much ISA 50x50x6, and so on. The
  BOM line is already consolidated by item and UOM, so this is a straight read of it;
* the free-issue list. Customer-supplied rubber, fasteners and bought-out items carry
  the catch-all item ``FIM`` with the real spec and piece count in the row description,
  so they can be counted and chased without inventing an item code for each.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

FREE_ISSUE_ITEM = "FIM"


def execute(filters=None):
	filters = filters or {}
	bom = filters.get("bom")
	bom_creator = filters.get("bom_creator")

	if not bom and not bom_creator:
		# Opening the report with nothing selected is normal: say what to pick instead of
		# throwing, so the filters stay usable.
		summary = [{"label": _("Nothing selected"), "value": _("Pick a BOM or a BOM Creator"), "datatype": "Data"}]
		return get_columns(), [], None, None, summary

	rows, doc_area = from_bom(bom) if bom else from_creator(bom_creator)

	if filters.get("free_issue_only"):
		rows = [row for row in rows if row["item_code"] == FREE_ISSUE_ITEM]

	rows.sort(key=lambda r: (r["item_code"] != FREE_ISSUE_ITEM, -flt(r["weight_kg"])))
	return get_columns(), rows, None, None, get_report_summary(rows, doc_area)


def get_columns():
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 210},
		{"fieldname": "item_name", "label": _("Description"), "fieldtype": "Data", "width": 260},
		{"fieldname": "source", "label": _("Source"), "fieldtype": "Data", "width": 110},
		{"fieldname": "part_numbers", "label": _("Drawing Positions"), "fieldtype": "Data", "width": 180},
		{"fieldname": "pieces", "label": _("Pieces"), "fieldtype": "Int", "width": 80},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "options": "uom", "width": 110},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "weight_kg", "label": _("Weight (kg)"), "fieldtype": "Float", "precision": 2, "width": 110},
		{"fieldname": "weight_pct", "label": _("% of Weight"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "paint_area", "label": _("Painted Area (m²)"), "fieldtype": "Float", "precision": 2, "width": 130},
	]


def from_bom(bom):
	doc = frappe.get_doc("BOM", bom)
	rows = []
	for item in doc.items:
		rows.append(
			make_row(
				item.item_code,
				item.item_name,
				item.stock_qty if item.stock_uom == "Kg" else item.qty,
				item.uom,
				item.get("fxl_pcs"),
				item.get("fxl_wt_total") or (flt(item.qty) if item.stock_uom == "Kg" else 0),
				item.get("fxl_area_total"),
			)
		)
	return rows, flt(doc.get("fxl_paint_area_m2"))


def from_creator(bom_creator):
	doc = frappe.get_doc("BOM Creator", bom_creator)
	merged = {}
	for item in doc.items:
		key = item.item_code
		row = merged.setdefault(
			key,
			{
				"item_code": item.item_code,
				"item_name": item.item_name or item.part_name,
				"qty": 0.0,
				"uom": item.stock_uom or item.uom,
				"pieces": 0,
				"weight_kg": 0.0,
				"paint_area": 0.0,
				"positions": [],
			},
		)
		row["qty"] += flt(item.qty)
		row["pieces"] += cint(item.get("fxl_pcs"))
		row["weight_kg"] += flt(item.get("fxl_wt_total")) or flt(item.qty)
		row["paint_area"] += flt(item.get("fxl_area_total"))
		if item.part_number:
			row["positions"].append(item.part_number)

	rows = [
		make_row(r["item_code"], r["item_name"], r["qty"], r["uom"], r["pieces"], r["weight_kg"], r["paint_area"], r["positions"])
		for r in merged.values()
	]
	# A design row carries no area of its own; the creator holds the tree total instead.
	return rows, flt(doc.get("fxl_paint_area_m2"))


def make_row(item_code, item_name, qty, uom, pieces, weight_kg, paint_area, positions=None):
	if positions is None:
		positions = frappe.get_all(
			"BOM Creator Item", filters={"item_code": item_code}, pluck="part_number", limit_page_length=0
		)
	return {
		"item_code": item_code,
		"item_name": item_name,
		"source": "Free Issue" if item_code == FREE_ISSUE_ITEM else "Purchased",
		"part_numbers": ", ".join(str(p) for p in positions if p),
		"pieces": cint(pieces),
		"qty": flt(qty, 3),
		"uom": uom,
		"weight_kg": flt(weight_kg, 3),
		"paint_area": flt(paint_area, 2),
	}


def get_report_summary(rows, doc_area=None):
	"""``doc_area`` is the document's own painted area: the rows can only add up to more or
	less than it, because a BOM line rounds its area to two decimals per line."""
	total = sum(flt(r["weight_kg"]) for r in rows) or 1
	free_issue = sum(flt(r["weight_kg"]) for r in rows if r["source"] == "Free Issue")
	purchased = total - free_issue if rows else 0
	area = flt(doc_area) if doc_area else sum(flt(r["paint_area"]) for r in rows)

	for row in rows:
		row["weight_pct"] = flt(flt(row["weight_kg"]) / total * 100, 1)

	return [
		{"label": _("Material Weight"), "value": f"{total:,.2f} kg", "datatype": "Data"},
		{"label": _("Purchased / Free Issue"), "value": f"{purchased:,.2f} / {free_issue:,.2f} kg", "datatype": "Data"},
		{"label": _("Painted Area"), "value": f"{area:,.2f} m²", "datatype": "Data"},
		{
			"label": _("Paint Intensity"),
			"value": f"{area / (total / 1000):,.1f} m²/MT" if total else "-",
			"datatype": "Data",
		},
		{"label": _("Item Lines"), "value": len(rows), "datatype": "Data"},
	]
