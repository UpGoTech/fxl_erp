"""Material weight, paint area and the free-issue list — for one design or a whole scope.

The report began as "one BOM, one page". The shop asks the same question of a bigger
thing — *what steel does FXL062 need?* — so the scope is now a cascade and the widest
one is a project:

	Project -> Sales Order -> BOM Creator -> BOM

Whichever level is chosen, the narrowest one wins and the rows are the same: weight
grouped by item, the drawing positions those items come from, painted area, and the
free-issue catch-all item ``FIM`` (customer-supplied rubber, fasteners and bought-outs,
whose real spec and piece count live in the row description).

Picking nothing but a project answers "every BOM Creator of every sales order of that
project", consolidated into one bill of materials.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

FREE_ISSUE_ITEM = "FIM"
DOC_OPEN = ("<", 2)


def execute(filters=None):
	filters = filters or {}
	bom = filters.get("bom")
	bom_creator = filters.get("bom_creator")
	sales_order = filters.get("sales_order")
	project = filters.get("project")

	if not (bom or bom_creator or sales_order or project):
		# Opening the report with nothing selected is normal: say what to pick instead of
		# throwing, so the filters stay usable.
		summary = [
			{
				"label": _("Nothing selected"),
				"value": _("Pick a Project, Sales Order, BOM Creator or BOM"),
				"datatype": "Data",
			}
		]
		return get_columns(), [], None, None, summary

	if bom:
		rows, doc_area = from_bom(bom)
		scope = _("BOM {0}").format(bom)
	else:
		creators = resolve_creators(bom_creator, sales_order, project)
		if not creators:
			summary = [
				{
					"label": _("No BOM Creator found"),
					"value": _("Nothing is linked to {0}").format(scope_label(project, sales_order, bom_creator)),
					"datatype": "Data",
				}
			]
			return get_columns(), [], None, None, summary
		rows, doc_area = from_creators(creators)
		scope = scope_label(project, sales_order, bom_creator, len(creators))

	if filters.get("free_issue_only"):
		rows = [row for row in rows if row["item_code"] == FREE_ISSUE_ITEM]

	rows.sort(key=lambda r: (r["item_code"] != FREE_ISSUE_ITEM, -flt(r["weight_kg"])))
	return get_columns(), rows, None, None, get_report_summary(rows, doc_area, scope)


def get_columns():
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 210},
		{"fieldname": "item_name", "label": _("Description"), "fieldtype": "Data", "width": 260},
		{"fieldname": "source", "label": _("Source"), "fieldtype": "Data", "width": 110},
		{"fieldname": "part_numbers", "label": _("Drawing Positions"), "fieldtype": "Data", "width": 180},
		{"fieldname": "pieces", "label": _("Pieces"), "fieldtype": "Int", "width": 80},
		{"fieldname": "docs", "label": _("Docs"), "fieldtype": "Int", "width": 60},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "options": "uom", "width": 110},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "weight_kg", "label": _("Weight (kg)"), "fieldtype": "Float", "precision": 2, "width": 110},
		{"fieldname": "weight_pct", "label": _("% of Weight"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "paint_area", "label": _("Painted Area (m²)"), "fieldtype": "Float", "precision": 2, "width": 130},
	]


# --- scope resolution -------------------------------------------------------------
#
# One rule, applied at every level: a document is in scope when it names the scope, and
# — for BOM Creators — also when it is merely *reachable* from it. The extra reach is
# what makes the Sales Order filter usable today: ``fxl_sales_order`` is only written
# once somebody links the design by hand, and the designs loaded in bulk carry it blank.


def resolve_creators(bom_creator=None, sales_order=None, project=None):
	"""The narrowest chosen scope wins: BOM Creator, then Sales Order, then Project."""
	if bom_creator:
		return [bom_creator]
	if sales_order:
		return creators_of_sales_order(sales_order)
	if project:
		return creators_of_project(project)
	return []


def creators_of_sales_order(sales_order):
	"""Creators pointing at this order, plus those that own one of its drawings."""
	names = set(
		frappe.get_all(
			"BOM Creator",
			filters={"fxl_sales_order": sales_order, "docstatus": DOC_OPEN},
			pluck="name",
		)
	)

	doc = frappe.get_doc("Sales Order", sales_order)
	item_codes = [row.item_code for row in doc.items if row.item_code]
	if doc.project and item_codes:
		names.update(
			frappe.get_all(
				"BOM Creator",
				filters={
					"fxl_sales_order": ("is", "not set"),
					"project": doc.project,
					"item_code": ("in", item_codes),
					"docstatus": DOC_OPEN,
				},
				pluck="name",
			)
		)

	return sorted(names)


def creators_of_project(project):
	"""Every creator of the project, including those reached through its sales orders."""
	names = set(
		frappe.get_all(
			"BOM Creator",
			filters={"project": project, "docstatus": DOC_OPEN},
			pluck="name",
		)
	)

	for sales_order in frappe.get_all(
		"Sales Order", filters={"project": project, "docstatus": DOC_OPEN}, pluck="name"
	):
		names.update(creators_of_sales_order(sales_order))

	return sorted(names)


def scope_label(project=None, sales_order=None, bom_creator=None, count=0):
	"""One line naming what the numbers below cover."""
	head = bom_creator or sales_order or project or _("nothing")
	tail = _("{0} BOM Creator(s)").format(count) if count else _("no BOM Creator")
	return f"{head} · {tail}"


# --- rows -------------------------------------------------------------------------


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
				cint(item.get("fxl_pcs")) or 1,
				item.get("fxl_wt_total") or (flt(item.qty) if item.stock_uom == "Kg" else 0),
				item.get("fxl_area_total"),
				None,
				1,
			)
		)
	return rows, flt(doc.get("fxl_paint_area_m2"))


def from_creators(creators):
	"""One bill of materials out of many design documents.

	Read with two queries rather than a document per creator: a project can hold fifty
	drawings, and the per-row fields are all we need.
	"""
	items = frappe.get_all(
		"BOM Creator Item",
		filters={"parent": ("in", creators)},
		fields=[
			"parent",
			"item_code",
			"item_name",
			"part_name",
			"part_number",
			"qty",
			"stock_uom",
			"uom",
			"exclude_from_bom",
		],
		limit_page_length=0,
	)

	merged = {}
	for item in items:
		if not item.item_code or cint(item.get("exclude_from_bom")):
			# An excluded row is a costing line, not material that gets bought.
			continue

		row = merged.setdefault(
			item.item_code,
			{
				"item_code": item.item_code,
				"item_name": item.item_name or item.part_name,
				"qty": 0.0,
				"uom": item.stock_uom or item.uom,
				"pieces": 0,
				"weight_kg": 0.0,
				"paint_area": 0.0,
				"positions": [],
				"docs": set(),
			},
		)
		row["qty"] += flt(item.qty)
		row["weight_kg"] += flt(item.qty)
		# One tree row is one cut piece; the item code may repeat across drawings.
		row["pieces"] += 1
		row["docs"].add(item.parent)
		if item.part_number:
			row["positions"].append(item.part_number)

	rows = [
		make_row(
			r["item_code"],
			r["item_name"],
			r["qty"],
			r["uom"],
			r["pieces"],
			r["weight_kg"],
			r["paint_area"],
			r["positions"],
			len(r["docs"]),
		)
		for r in merged.values()
	]

	# A design row carries no area of its own; each creator holds its tree total instead.
	areas = frappe.get_all(
		"BOM Creator", filters={"name": ("in", creators)}, pluck="fxl_paint_area_m2"
	)
	return rows, sum(flt(area) for area in areas)


def make_row(item_code, item_name, qty, uom, pieces, weight_kg, paint_area, positions=None, docs=1):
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
		"docs": cint(docs),
		"qty": flt(qty, 3),
		"uom": uom,
		"weight_kg": flt(weight_kg, 3),
		"paint_area": flt(paint_area, 2),
	}


def get_report_summary(rows, doc_area=None, scope=None):
	"""``doc_area`` is the document's own painted area: the rows can only add up to more or
	less than it, because a BOM line rounds its area to two decimals per line."""
	total = sum(flt(r["weight_kg"]) for r in rows) or 1
	free_issue = sum(flt(r["weight_kg"]) for r in rows if r["source"] == "Free Issue")
	purchased = total - free_issue if rows else 0
	area = flt(doc_area) if doc_area else sum(flt(r["paint_area"]) for r in rows)

	for row in rows:
		row["weight_pct"] = flt(flt(row["weight_kg"]) / total * 100, 1)

	summary = [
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
	if scope:
		summary.append({"label": _("Scope"), "value": scope, "datatype": "Data"})
	return summary
