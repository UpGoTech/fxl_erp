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

from fxl_erp.overrides.paint import creator_tree_leaves, plate_area_per_kg
from fxl_erp.overrides.paint_data import item_profiles

FREE_ISSUE_ITEM = "FIM"
# Catch-all codes print their identity in the row text, not in the item name: free issue
# carries rubber and fasteners, MCH carries bought-out turned parts. The peek gives both
# the compact layout (description column, no plate dimensions).
MACHINED_ITEM = "MCH"
# Bought-out material the customer does not supply free: wire mesh, inspection doors,
# fasteners on drawings whose PO does not exclude them.
BOUGHT_OUT_ITEM = "BOI"
CATCH_ALL_ITEMS = (FREE_ISSUE_ITEM, MACHINED_ITEM, BOUGHT_OUT_ITEM)
DOC_OPEN = ("<", 2)


def pos_of(row, fallback_index=False):
	"""What the shop calls this part on the drawing — the report's "Pos".

	``fxl_pos_no`` is the POS number typed on the BOM Creator (the Part details
	dialog). ERPNext's own ``part_number`` is not a position: the design tree uses it
	as the node key and ``BOM Creator.set_part_number`` fills it with the item code
	when it is empty, so on a hand-built design it silently reads as the item code.
	The row number is the last resort, and only where nothing else identifies the part.
	"""
	pos = str(row.get("fxl_pos_no") or "").strip()
	if pos:
		return pos

	part_number = str(row.get("part_number") or "").strip()
	if part_number:
		return part_number

	return str(row.get("idx") or "") if fallback_index else ""


def live_creators(creators):
	"""One design counts once.

	A corrected upload becomes a second BOM Creator for the same item, because ERPNext
	forbids editing a submitted design. Both are submitted documents, so counting both
	would double every weight on that drawing: keep the one whose BOM is the item's
	default (falling back to the newest) and drop the rest.
	"""
	if not creators:
		return creators

	rows = frappe.get_all(
		"BOM Creator",
		filters={"name": ["in", list(creators)]},
		fields=["name", "design_name", "creation"],
		limit_page_length=0,
	)
	by_design = {}
	for row in rows:
		by_design.setdefault(row.get("design_name") or row["name"], []).append(row)
	if all(len(group) == 1 for group in by_design.values()):
		return creators

	bom_of = {
		row.get("bom_creator"): row.get("name")
		for row in frappe.get_all(
			"BOM",
			filters={"bom_creator": ["in", list(creators)]},
			fields=["name", "bom_creator"],
			limit_page_length=0,
		)
	}
	profiles = item_profiles(list(by_design))

	keep = set()
	for design, group in by_design.items():
		if len(group) == 1:
			keep.add(group[0]["name"])
			continue
		newest_first = sorted(group, key=lambda row: str(row.get("creation") or ""), reverse=True)
		default = (profiles.get(design) or {}).get("default_bom")
		chosen = next(
			(row for row in newest_first if default and bom_of.get(row["name"]) == default),
			newest_first[0],
		)
		keep.add(chosen["name"])

	return [name for name in creators if name in keep]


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
		order_qty = None
	else:
		creators = live_creators(resolve_creators(bom_creator, sales_order, project))
		if not creators:
			summary = [
				{
					"label": _("No BOM Creator found"),
					"value": _("Nothing is linked to {0}").format(scope_label(project, sales_order, bom_creator)),
					"datatype": "Data",
				}
			]
			return get_columns(), [], None, None, summary
		orders = orders_in_scope(project, sales_order, creators)
		rows, doc_area = from_creators(creators, orders)
		scope = scope_label(project, sales_order, bom_creator, len(creators), orders)
		order_qty = project_order_qty(project)

	# Totals, percentages and paint intensity stay those of the whole bill: "free issue
	# only" narrows the table, it does not change what the scope weighs.
	summary = get_report_summary(rows, doc_area, scope, order_qty)
	if filters.get("free_issue_only"):
		rows = [row for row in rows if row["item_code"] == FREE_ISSUE_ITEM]
		summary = [card for card in summary if card["label"] != _("Item Lines")]
		summary.append({"label": _("Item Lines"), "value": len(rows), "datatype": "Data"})

	rows.sort(key=lambda r: item_sort_key(r["item_code"]))
	return get_columns(), rows, None, None, summary


def get_columns():
	return [
		# Data, not Link: a Link column prints "PL-E250-10MM: MS Plate E250 10 MM Thk",
		# and the code is what the shop reads.
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Data", "width": 200},
		{"fieldname": "item_name", "label": _("Description"), "fieldtype": "Data", "width": 280},
		{"fieldname": "pieces", "label": _("Pieces"), "fieldtype": "Int", "width": 80},
		{"fieldname": "docs", "label": _("Drawings"), "fieldtype": "Int", "width": 90},
		# No "options": "uom" — on a Float column Frappe reads options as the row field
		# holding the unit and stamps "Kg" in front of every quantity. UOM has its own column.
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "precision": 3, "width": 110},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "weight_kg", "label": _("Weight (kg)"), "fieldtype": "Float", "precision": 2, "width": 110},
		# Float, not Percent: Frappe's total row *averages* a Percent column, so the
		# footer read 3.44% instead of 100%. A float totals honestly.
		{"fieldname": "weight_pct", "label": _("Weight (%)"), "fieldtype": "Float", "precision": 1, "width": 100},
		{"fieldname": "paint_area", "label": _("Paint Area (m²)"), "fieldtype": "Float", "precision": 2, "width": 130},
		# Plate is bought by the square metre, section by the metre, so the cell carries
		# its own unit and the two totals sit in the summary cards.
		{"fieldname": "measure_text", "label": _("Area (m²) / Length (m)"), "fieldtype": "Data", "width": 150},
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


def orders_in_scope(project=None, sales_order=None, creators=None):
	"""The orders whose quantities decide how many of each design get built."""
	if sales_order:
		return [sales_order]

	names = set()
	if project:
		names.update(
			frappe.get_all("Sales Order", filters={"project": project, "docstatus": DOC_OPEN}, pluck="name")
		)
	if creators:
		names.update(
			name
			for name in frappe.get_all(
				"BOM Creator",
				filters={"name": ("in", creators), "fxl_sales_order": ("is", "set")},
				pluck="fxl_sales_order",
			)
			if name
		)
	return sorted(names)


def required_by_design(creators, sales_orders=None):
	"""How many of each design the order actually asks for.

	A design covers **one** fabricated item; the Sales Order line says how many are to be
	built. Reading the BOM Creator alone therefore answers for a single piece, and a
	chute ordered twice comes out at half its real weight — the whole point of the
	multiplicand below.
	"""
	meta = frappe.get_all(
		"BOM Creator",
		filters={"name": ("in", creators)},
		fields=["name", "item_code", "fxl_sales_order"],
		limit_page_length=0,
	)
	if not sales_orders:
		return {row.name: 1.0 for row in meta}

	# Ordered quantity per (order, item), summed: the same drawing can sit on two lines.
	per_order = {}
	for line in frappe.get_all(
		"Sales Order Item",
		filters={"parent": ("in", list(sales_orders)), "docstatus": DOC_OPEN},
		fields=["parent", "item_code", "qty"],
		limit_page_length=0,
	):
		lines = per_order.setdefault(line.parent, {})
		lines[line.item_code] = lines.get(line.item_code, 0.0) + flt(line.qty)

	required = {}
	for row in meta:
		linked = row.get("fxl_sales_order")
		orders = [linked] if linked in sales_orders else sales_orders
		ordered = sum(per_order.get(order, {}).get(row.item_code, 0.0) for order in orders)
		# A design nobody ordered (a superseded drawing, a spare) still counts once.
		required[row.name] = ordered or 1.0
	return required


def project_order_qty(project):
	"""The weight the customer actually bought, for the eyeball check against material."""
	if not project:
		return None
	order_qty, uom = frappe.db.get_value("Project", project, ["fxl_order_qty", "fxl_order_uom"]) or (None, None)
	if not flt(order_qty):
		return None
	return f"{flt(order_qty):,.2f} {uom or 'Kg'}"


def scope_label(project=None, sales_order=None, bom_creator=None, count=0, orders=None):
	"""One line naming what the numbers below cover."""
	head = bom_creator or sales_order or project or _("nothing")
	if not count:
		tail = _("no drawing")
	elif count == 1:
		tail = _("1 drawing")
	else:
		tail = _("{0} drawings").format(count)
	label = f"{head} · {tail}"
	if orders and not sales_order:
		label += " · " + _("{0} order(s)").format(len(orders))
	return label


# --- default order ----------------------------------------------------------------
#
# The bill reads in buying order: plate, rolled section, free issue. Inside plate the
# grade decides — E250, then E350, then every other grade alphabetically. Inside
# sections the profile decides, in the order the steel yard is stacked: angle, channel,
# beam, parallel flange, universal, flat, rod, pipe; an unknown profile sorts last with
# its neighbours.

SECTION_ORDER = ["ISA", "ISMC", "ISMB", "NPB", "UB", "UC", "FLAT", "ROD", "PIPE"]
GRADE_ORDER = ["E250", "E350"]


def grade_rank(grade):
	return GRADE_ORDER.index(grade) if grade in GRADE_ORDER else len(GRADE_ORDER)


def item_sort_key(item_code):
	"""Sort key: (family, profile, grade, tie-breaker, item code).

	Families are ordered as the material is bought — plate, rolled section, free
	issue — and anything that is neither (a finished good, a bought-out assembly)
	sinks below them.
	"""
	code = (item_code or "").upper()
	parts = code.split("-")
	family = parts[0]
	grade = parts[1] if len(parts) > 1 else ""

	if code == FREE_ISSUE_ITEM:
		return (2, 0, 0, "", code)
	if family == "PL":
		return (0, 0, grade_rank(grade), grade, code)
	if family == "MSH":
		# sheet goods, so it sits with the plates rather than with the long stock
		return (0, 1, 0, "", code)
	if family == "SEC":
		profile = parts[2] if len(parts) > 2 else ""
		rank = SECTION_ORDER.index(profile) if profile in SECTION_ORDER else len(SECTION_ORDER)
		return (1, rank, grade_rank(grade), f"{grade}-{profile}", code)
	return (3, 0, 0, "", code)


# --- rows -------------------------------------------------------------------------


def from_bom(bom):
	doc = frappe.get_doc("BOM", bom)
	profiles = item_profiles([item.item_code for item in doc.items if item.item_code])
	rows = []
	for item in doc.items:
		profile = profiles.get(item.item_code) or {}
		pieces = cint(item.get("fxl_pcs")) or 1
		area_m2, length_m = measure_of(
			profile,
			[
				{
					"pieces": pieces,
					"length": flt(item.get("fxl_dim_l_mm")),
					"width": flt(item.get("fxl_dim_w_mm")),
				}
			],
			flt(item.get("fxl_wt_total")) or (flt(item.qty) if item.stock_uom == "Kg" else 0),
		)
		rows.append(
			make_row(
				item.item_code,
				item.item_name,
				item.stock_qty if item.stock_uom == "Kg" else item.qty,
				item.uom,
				pieces,
				item.get("fxl_wt_total") or (flt(item.qty) if item.stock_uom == "Kg" else 0),
				item.get("fxl_area_total"),
				1,
				measure_text(area_m2, length_m),
				area_m2,
				length_m,
				profile.get("fxl_material_form") or "",
			)
		)
	return rows, flt(doc.get("fxl_paint_area_m2"))


def design_pool(creators):
	"""The designs in scope plus every design their rows may point at.

	A row whose item has its own BOM Creator is not material: it is a sub-assembly,
	and its plates and sections belong to the parent. To explode it the sub-design has
	to be read too, so the pool grows until no new design is reachable — three rounds
	covers any nesting this shop builds.
	"""
	pool = set(creators)
	for _ in range(3):
		codes = {
			code
			for code in frappe.get_all(
				"BOM Creator Item",
				filters={"parent": ("in", sorted(pool))},
				pluck="item_code",
				limit_page_length=0,
			)
			if code
		}
		if not codes:
			break
		more = set(
			frappe.get_all(
				"BOM Creator",
				filters={"item_code": ("in", sorted(codes)), "docstatus": DOC_OPEN},
				pluck="name",
			)
		)
		if more <= pool:
			break
		pool |= more
	return sorted(pool)


def ordered_item_codes(sales_orders):
	"""Item codes the orders in scope actually ask for."""
	if not sales_orders:
		return set()
	return {
		code
		for code in frappe.get_all(
			"Sales Order Item",
			filters={"parent": ("in", list(sales_orders)), "docstatus": DOC_OPEN},
			pluck="item_code",
			limit_page_length=0,
		)
		if code
	}


def collect_material(creator, multiplier, root, material, seen, rows_by_creator, designs):
	"""Add one design's material to ``material``, exploding the rows that are designs.

	``multiplier`` is how many of this design are being built; a sub-assembly row
	passes *its own* quantity down, so a chute used twice in a drawing ordered twice
	contributes its plates four times.
	"""
	if not multiplier or creator in seen:
		return
	seen = seen | {creator}

	for row, qty, units, count in creator_tree_leaves(rows_by_creator.get(creator, []), multiplier):
		code = row.item_code
		sub = designs.get(code)
		if sub and sub != creator:
			collect_material(sub, units, root, material, seen, rows_by_creator, designs)
			continue

		entry = material.setdefault(
			code, {"qty": 0.0, "pieces": 0, "roots": set(), "row": row, "by_drawing": {}, "parts": []}
		)
		entry["qty"] += qty

		# A row carries its own piece count (4 offs of a 1,717 mm flat), and nesting or the
		# ordered quantity says how many times the row itself is built.
		units = int(round(count)) or 1
		pieces = (cint(row.get("fxl_pcs")) or 1) * units
		entry["pieces"] += pieces
		entry["roots"].add(root)

		# Keep the per-drawing trace while collecting: this is what the peek view shows.
		detail = entry["by_drawing"].setdefault(root, {"qty": 0.0, "pieces": 0, "part_numbers": []})
		detail["qty"] += qty
		detail["pieces"] += pieces
		if row.get("part_number") or row.get("fxl_pos_no"):
			detail["part_numbers"].append(pos_of(row))

		# ...and the part itself, for the drawing-by-drawing table in the peek.
		entry["parts"].append(
			{
				"drawing": creator,
				"part_number": pos_of(row),
				"length": flt(row.get("fxl_dim_l_mm")),
				"width": flt(row.get("fxl_dim_w_mm")),
				"pieces": pieces,
				"weight_kg": qty,
				# The free-issue item is one code for everything, so the row's own text is
				# the only thing that says what it is: "gasket 3*30 rubber (2 nos)".
				"description": row.get("part_name") or row.get("description") or "",
			}
		)


def resolve_designs(designs, project):
	"""``{item_code: BOM Creator}``, taking this project's design where it has one."""
	resolved = {}
	for code, by_project in designs.items():
		if project and by_project.get(project):
			resolved[code] = by_project[project]
		elif by_project:
			resolved[code] = by_project[sorted(by_project)[0]]
	return resolved


def material_of(creators, sales_orders=None):
	"""The consolidated material behind the rows: ``{item_code: entry}``.

	Every design is multiplied by the quantity its order asks for, and every row that
	is itself a design — a sub-assembly carrying its own BOM Creator — is replaced by
	that design's material at the quantity the parent asks for. A chute made of eight
	plates never shows as a chute; the plates carry its weight.

	Each entry keeps ``by_drawing``: which drawing contributed how much, and the part
	numbers it did it under. That is the trace the peek view opens.
	"""
	required = required_by_design(creators, sales_orders)

	pool = design_pool(creators)
	meta = frappe.get_all(
		"BOM Creator",
		filters={"name": ("in", pool)},
		fields=["name", "item_code", "project"],
		limit_page_length=0,
	)
	project_of = {row.name: row.get("project") for row in meta}

	# One design per item code, preferring the one from the row's own project.
	designs = {}
	for row in meta:
		if row.item_code:
			designs.setdefault(row.item_code, {})[project_of[row.name]] = row.name

	items = frappe.get_all(
		"BOM Creator Item",
		filters={"parent": ("in", pool)},
		fields=[
			"parent",
			"node_id",
			"parent_node_id",
			"item_code",
			"item_name",
			"part_name",
			"part_number",
			"fxl_pos_no",
			"qty",
			"stock_qty",
			"conversion_factor",
			"stock_uom",
			"uom",
			"exclude_from_bom",
			"fxl_pcs",
			"fxl_dim_l_mm",
			"fxl_dim_w_mm",
			"part_name",
			"description",
		],
		limit_page_length=0,
	)
	rows_by_creator = {}
	for item in items:
		rows_by_creator.setdefault(item.parent, []).append(item)

	# A design that another design consumes is a component, not a line of its own — but
	# only if the order does not also sell it directly.
	sold = ordered_item_codes(sales_orders)
	used_as_row = {item.item_code for item in items if item.item_code}
	item_of = {row.name: row.item_code for row in meta}

	material = {}
	for creator in creators:
		item_code = item_of.get(creator)
		if item_code not in sold and item_code in used_as_row:
			continue  # counted under the drawings that use it
		collect_material(
			creator,
			required.get(creator, 1.0),
			creator,
			material,
			frozenset(),
			rows_by_creator,
			resolve_designs(designs, project_of.get(creator)),
		)

	return material


def measure_of(profile, parts, weight_kg=0.0):
	"""Area for a 2-D item, length for a 1-D one.

	Plate and sheet are bought by the square metre, angles, channels, flats, rods and
	pipes by the metre. The distinction is the item's material form, the same field the
	dimensional-steel guard uses.

	The area is taken from the weight and the plate thickness (kg ÷ 7.85 × mm), not from
	the cut rectangle: the weight is what the drawing prints and what the report totals,
	so the two columns can never disagree, and a mis-read cut size cannot inflate the
	sheet order. A plate without a thickness falls back to its cut rectangles.
	"""
	profile = profile or {}
	form = profile.get("fxl_material_form")
	thickness = flt(profile.get("fxl_thickness_mm"))
	kg_per_m = flt(profile.get("fxl_kg_per_m"))
	area = 0.0
	length = 0.0

	if form == "Plate" and thickness > 0 and flt(weight_kg) > 0:
		return flt(weight_kg) * plate_area_per_kg(thickness, sides=1), 0.0

	# Mesh has no thickness: its kg/m2 divides straight into the sheet area.
	kg_per_m2 = flt((profile or {}).get("fxl_kg_per_m2"))
	if form == "Mesh" and kg_per_m2 > 0 and flt(weight_kg) > 0:
		return flt(weight_kg) / kg_per_m2, 0.0

	for part in parts or []:
		pieces = cint(part.get("pieces")) or 1
		l_mm = flt(part.get("length"))
		w_mm = flt(part.get("width"))
		if form == "Plate" and l_mm and w_mm:
			area += pieces * l_mm * w_mm / 1_000_000
		elif form == "Mesh" and l_mm and w_mm:
			area += pieces * l_mm * w_mm / 1_000_000
		elif form == "Section":
			if l_mm:
				length += pieces * l_mm / 1000

	# Length is what the shop issues from stores, so the cut lines win; kilo per metre
	# only stands in when a row has no cut size recorded.
	if form == "Section" and not length and kg_per_m > 0 and flt(weight_kg) > 0:
		length = flt(weight_kg) / kg_per_m
	return area, length


def measure_text(area, length):
	"""One cell for either measure — the unit is written with the number."""
	if area:
		return f"{area:,.3f} m²"
	if length:
		return f"{length:,.2f} m"
	return ""


def from_creators(creators, sales_orders=None):
	"""The report rows: one line per item, plus the painted area of the whole bill."""
	material = material_of(creators, sales_orders)

	profiles = item_profiles([code for code in material if code])
	rows = []
	for code, entry in material.items():
		source = entry["row"]
		uom = source.get("stock_uom") or source.get("uom")
		profile = profiles.get(code) or {}
		paintable = 1 if profile.get("fxl_is_paintable", 1) else 0
		weight_kg = entry["qty"] if uom == "Kg" else 0.0
		area_m2, length_m = measure_of(profile, entry.get("parts"), weight_kg)
		measure_kind = profile.get("fxl_material_form") or ""
		rows.append(
			make_row(
				code,
				source.get("item_name") or source.get("part_name"),
				entry["qty"],
				uom,
				entry["pieces"],
				entry["qty"] if uom == "Kg" else 0.0,
				entry["qty"] * flt(profile.get("fxl_area_per_unit")) if paintable else 0.0,
				len(entry["roots"]),
				measure_text(area_m2, length_m),
				area_m2,
				length_m,
				measure_kind,
			)
		)

	return rows, sum(flt(row["paint_area"]) for row in rows)


def material_of_bom(bom, item_code):
	"""The same shape as ``material_of`` for a single submitted BOM."""
	doc = frappe.get_doc("BOM", bom)
	rows = [row for row in doc.items if row.item_code == item_code]
	if not rows:
		return None

	qty = 0.0
	area = 0.0
	first = rows[0]
	for row in rows:
		qty += flt(row.stock_qty) if row.stock_uom == "Kg" else flt(row.qty)
		area += flt(row.get("fxl_area_total"))

	pieces = sum((cint(row.get("fxl_pcs")) or 1) for row in rows)
	parts = [
		{
			"drawing": bom,
			"part_number": pos_of(row, fallback_index=True),
			"length": flt(row.get("fxl_dim_l_mm")),
			"width": flt(row.get("fxl_dim_w_mm")),
			"pieces": cint(row.get("fxl_pcs")) or 1,
			"weight_kg": flt(row.stock_qty) if row.stock_uom == "Kg" else flt(row.qty),
		}
		for row in rows
	]

	return {
		"row": first,
		"qty": qty,
		"pieces": pieces,
		"roots": {bom},
		"parts": parts,
		"by_drawing": {bom: {"qty": qty, "pieces": pieces, "part_numbers": []}},
	}


def resolve_scope(filters):
	"""Creators and orders behind a filter set — the same resolution the report runs."""
	filters = filters or {}
	project = filters.get("project")
	sales_order = filters.get("sales_order")
	creators = resolve_creators(filters.get("bom_creator"), sales_order, project)
	return creators, orders_in_scope(project, sales_order, creators)


@frappe.whitelist()
def get_item_detail(item_code, filters=None):
	"""Where one summary line comes from: the item, and every drawing that feeds it.

	Backs the peek view — the report says 3,624 kg of 10 mm plate, this says which
	drawings asked for it, under which part numbers, and how much paint that carried.
	"""
	if not item_code:
		frappe.throw(_("Pick a row first."))

	frappe.has_permission("BOM", "read", throw=True)

	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})

	if filters.get("bom"):
		# A single BOM is one document, so it is the only drawing there is.
		entry = material_of_bom(filters["bom"], item_code)
	else:
		creators, orders = resolve_scope(filters)
		entry = material_of(creators, orders).get(item_code)
	if not entry:
		frappe.throw(_("{0} is not in this scope.").format(item_code))

	source = entry["row"]
	uom = source.get("stock_uom") or source.get("uom")
	profile = item_profiles([item_code]).get(item_code) or {}
	item_row = (
		frappe.db.get_value(
			"Item", item_code, ["item_group", "description", "stock_uom"], as_dict=True
		)
		or {}
	)
	paintable = 1 if profile.get("fxl_is_paintable", 1) else 0
	area_per_unit = flt(profile.get("fxl_area_per_unit")) if paintable else 0.0

	# One line per part position: which drawing, where on it, how big, how many, how heavy.
	# The drawing that owns the row, which for an exploded sub-assembly is the
	# sub-design, not the parent that uses it.
	names = {part["drawing"] for part in entry["parts"]}
	designs = {
		row.name: (row.get("design_name") or row.get("item_code") or row.name)
		for row in frappe.get_all(
			"BOM Creator",
			filters={"name": ("in", sorted(names))},
			fields=["name", "item_code", "design_name"],
			limit_page_length=0,
		)
	}

	# A part on a drawing used five times arrives five times; it is one line of that
	# drawing, so the copies are folded back together.
	merged = {}
	for part in entry["parts"]:
		key = (
			part["drawing"],
			part["part_number"],
			part["length"],
			part["width"],
			part.get("description"),
		)
		row = merged.setdefault(
			key,
			{
				"drawing": designs.get(part["drawing"]) or part["drawing"],
				"drawing_ref": part["drawing"],
				"part_number": part["part_number"],
				"length": flt(part["length"], 2),
				"width": flt(part["width"], 2),
				"pieces": 0,
				"weight_kg": 0.0,
				"description": part.get("description") or "",
			},
		)
		row["pieces"] += cint(part["pieces"]) or 1
		row["weight_kg"] += flt(part["weight_kg"])

	parts = []
	for row in merged.values():
		weight = flt(row["weight_kg"], 3) if uom == "Kg" else 0.0
		part_area, part_length = measure_of(profile, [row], weight)
		parts.append(
			{
				**row,
				"weight_kg": weight,
				"unit_weight": flt(weight / row["pieces"], 3) if row["pieces"] else 0.0,
				"paint_area": flt(row["weight_kg"]) * area_per_unit,
				"measure": measure_text(part_area, part_length),
				"area_m2": flt(part_area, 3),
				"length_m": flt(part_length, 2),
			}
		)
	parts.sort(key=lambda row: (row["drawing"], row["part_number"]))

	total_area = sum(flt(row["paint_area"]) for row in parts)
	return {
		"item": {
			"item_code": item_code,
			"item_name": source.get("item_name") or source.get("part_name"),
			"item_group": item_row.get("item_group"),
			"description": item_row.get("description"),
			"stock_uom": uom,
			"drawing_no": profile.get("fxl_drawing_no"),
			"drawing_rev": profile.get("fxl_drawing_rev"),
			"area_per_unit": area_per_unit,
			"paintable": paintable,
			# "Plate" or "Mesh": both are m² but the peek must not call sheet goods plate
			"measure_kind": profile.get("fxl_material_form") or "",
			# One code for many unrelated pieces (FIM, MCH), so the row text is what
			# identifies the line — the peek lays these out with a description column.
			"is_free_issue": item_code == FREE_ISSUE_ITEM,
			"is_catch_all": item_code in CATCH_ALL_ITEMS,
		},
		"totals": {
			"pieces": entry["pieces"],
			"qty": flt(entry["qty"], 3),
			"weight_kg": flt(entry["qty"], 3) if uom == "Kg" else 0.0,
			"paint_area": total_area,
			"area_m2": flt(sum(flt(row["area_m2"]) for row in parts), 3),
			"length_m": flt(sum(flt(row["length_m"]) for row in parts), 2),
			"drawings": len(names),
		},
		"parts": parts,
	}


@frappe.whitelist()
def export_item_detail(item_code, filters=None):
	"""The peek as a workbook — the same rows the drawer shows, one sheet."""
	from frappe.utils.xlsxutils import make_xlsx

	detail = get_item_detail(item_code, filters)
	item = detail["item"]
	totals = detail["totals"]
	parts = detail["parts"]
	free_issue = item.get("is_catch_all")

	if free_issue:
		headers = [
			_("Drawing"),
			_("Pos"),
			_("Description"),
			_("L (mm)"),
			_("Qty"),
			_("Total Wt (kg)"),
		]
	else:
		headers = [
			_("Drawing"),
			_("Pos"),
			_("L (mm)"),
			_("W (mm)"),
			_("Qty"),
			_("Unit Wt (kg)"),
			_("Total Wt (kg)"),
			_("Paint Area (m²)"),
			_("Area (m²) / Length (m)"),
		]

	data = [[item.get("item_code"), item.get("item_name")], [], headers]
	for part in parts:
		if free_issue:
			data.append(
				[
					part["drawing"],
					part["part_number"],
					part["description"],
					part["length"] or None,
					part["pieces"],
					part["weight_kg"],
				]
			)
		else:
			data.append(
				[
					part["drawing"],
					part["part_number"],
					part["length"] or None,
					part["width"] or None,
					part["pieces"],
					part["unit_weight"],
					part["weight_kg"],
					part["paint_area"],
					part.get("measure") or "",
				]
			)

	total_row = [_("Total"), "", ""]
	if free_issue:
		total_row = [_("Total"), "", "", "", totals["pieces"], totals["weight_kg"]]
	else:
		total_row = [_("Total"), "", "", "", totals["pieces"], None, totals["weight_kg"], totals["paint_area"], ""]
	data.append(total_row)

	xlsx = make_xlsx(data, "Material Trace")
	frappe.local.response.filename = f"{item_code} - material trace.xlsx"
	frappe.local.response.filecontent = xlsx.getvalue()
	frappe.local.response.type = "download"


def make_row(
	item_code, item_name, qty, uom, pieces, weight_kg, paint_area, docs=1,
	measure="", measure_area=0.0, measure_length=0.0, measure_kind="",
):
	return {
		"item_code": item_code,
		"item_name": item_name,
		# Kept off the table but still drives the free-issue split in the summary.
		"source": "Free Issue" if item_code == FREE_ISSUE_ITEM else "Purchased",
		"pieces": cint(pieces),
		"docs": cint(docs),
		"qty": flt(qty, 3),
		"uom": uom,
		"weight_kg": flt(weight_kg, 3),
		"paint_area": flt(paint_area, 2),
		# Displayed as "12.345 m²" or "1,240.50 m"; the two floats stay hidden and feed
		# the summary cards, because one column cannot carry two units into a total.
		"measure_text": measure,
		# Plate and mesh are both m² but they are not the same purchase, so the cards
		# keep them apart: "Plate Area" must never absorb sheet goods.
		"measure_kind": measure_kind,
		"measure_area": flt(measure_area, 3),
		"measure_length": flt(measure_length, 2),
	}


def get_report_summary(rows, doc_area=None, scope=None, order_qty=None):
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

	plate_area = sum(flt(row.get("measure_area")) for row in rows if row.get("measure_kind") == "Plate")
	mesh_area = sum(flt(row.get("measure_area")) for row in rows if row.get("measure_kind") == "Mesh")
	section_length = sum(flt(row.get("measure_length")) for row in rows)
	if plate_area:
		summary.append({"label": _("Plate Area"), "value": f"{plate_area:,.3f} m²", "datatype": "Data"})
	if mesh_area:
		# Sheet goods are a different purchase from plate; folding them into "Plate Area"
		# reads as if the shop had to buy that much more plate.
		summary.append({"label": _("Mesh Area"), "value": f"{mesh_area:,.3f} m²", "datatype": "Data"})
	if section_length:
		summary.append({"label": _("Section Length"), "value": f"{section_length:,.2f} m", "datatype": "Data"})
	if order_qty:
		summary.append({"label": _("Order Qty"), "value": order_qty, "datatype": "Data"})
	if scope:
		summary.append({"label": _("Scope"), "value": scope, "datatype": "Data"})
	return summary
