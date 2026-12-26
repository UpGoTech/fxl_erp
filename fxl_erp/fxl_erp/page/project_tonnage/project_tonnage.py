# Copyright (c) 2026, UpGo Technologies
# For license information, please see license.txt
"""Project tonnage overview — the data behind the Project Tonnage page.

Three tonnages per project, all in metric tonnes:

    ordered     Project.fxl_order_qty_mt          (the customer PO's finish weight)
    released    sum(Sales Order Item.total_weight) over submitted orders ÷ 1000
                — "a lot exists", i.e. drawings received and a release raised
    issued      sum(Work Order qty × the BOM's kg per unit) ÷ 1000 over Work Orders
                that are not cancelled — "the shop floor has been told to make it"

Ordering, releasing and manufacturing are three different events on three different
documents, and only the ordered figure is a stored field. Everything else is summed
here so the page never has to trust a single denormalised column.

The arithmetic lives in `summarise()` and is pure; `get_overview()` only fetches.
Same split as `overrides/cutlist.py` and `overrides/paint.py`, for the same reason:
the tie-out is testable without a site.
"""

import frappe

# Tonnage bases, quoted in the page footer and in the KPI tooltips. Kept here so the
# page and this module cannot drift apart.
BASIS = {
	"ordered": "Project → Order Qty (MT), the PO's finish weight",
	"released": "Sales Order Item.total_weight (kg) ÷ 1000, submitted orders only",
	"issued": "Work Order qty × the BOM's kg per finished unit ÷ 1000, cancelled excluded",
}

PROJECT_FIELDS = (
	"name",
	"project_name",
	"customer",
	"status",
	"expected_start_date",
	"expected_end_date",
	"fxl_order_qty_mt",
	"fxl_order_qty",
	"fxl_total_order_value",
	"fxl_client_po_no",
	"fxl_transport_scope",
)


def _as_filters(filters):
	"""Accept the dict a page sends, a JSON string, or nothing at all.

	A Number Card passes its own filter *list* (`[[doctype, field, op, value], …]`); this
	page has no use for it — its filters are the four named ones — so anything that is not
	a mapping is treated as no filters rather than blowing up the card.
	"""
	if not filters:
		return {}
	if isinstance(filters, str):
		filters = frappe.parse_json(filters)
	return filters if isinstance(filters, dict) else {}


@frappe.whitelist()
def get_overview(filters=None):
	"""Whitelisted: the rows and the totals for the tonnage page.

	`filters` carries what the Project list view can filter on, plus the two the page
	adds because they are what the page is *for*:

	    customer, status          — equality against Project
	    from_date, to_date        — expected_end_date range
	    search                    — Project ID or project_name, contains
	    only_lots                 — only projects with a submitted Sales Order
	"""
	filters = _as_filters(filters)

	db_filters = []
	if filters.get("customer"):
		db_filters.append(["customer", "=", filters["customer"]])
	if filters.get("status"):
		db_filters.append(["status", "=", filters["status"]])
	if filters.get("from_date"):
		db_filters.append(["expected_end_date", ">=", filters["from_date"]])
	if filters.get("to_date"):
		db_filters.append(["expected_end_date", "<=", filters["to_date"]])

	projects = frappe.get_all(
		"Project",
		fields=list(PROJECT_FIELDS),
		filters=db_filters,
		order_by="name asc",
		limit_page_length=0,
	)

	ids = [p["name"] for p in projects]
	so_map = _sales_order_totals(ids)

	# Work orders are the only figure whose query reaches two doctypes this app does not
	# own (Work Order, BOM). If that breaks, the page must still show what it can and say
	# so — a blank dashboard reads as "no tonnage", which is a wrong answer, not a
	# missing one.
	warnings = []
	try:
		wo_map = _work_order_totals(ids)
	except Exception:
		frappe.log_error(
			title="Project Tonnage: work order tonnage failed",
			message=frappe.get_traceback(),
		)
		wo_map = {}
		warnings.append("Work order tonnage could not be read — see Error Log.")

	rows, totals = summarise(projects, so_map, wo_map)

	needle = (filters.get("search") or "").strip().lower()
	if needle:
		rows = [
			r
			for r in rows
			if needle in (r["id"] or "").lower() or needle in (r["name"] or "").lower()
		]
	if filters.get("only_lots"):
		rows = [r for r in rows if r["so_count"]]

	# Project ID ascending is the default, the same order the list view opens in; the page
	# offers a click on any column for the rest (order_mt, so_mt, wo_mt, balance_mt, end,
	# status, name), so the server never has to know how the reader is sorting.
	rows.sort(key=lambda r: r["id"])
	totals = _totals(rows)

	return {
		"rows": rows,
		"totals": totals,
		"as_of": frappe.utils.nowdate(),
		"currency": frappe.db.get_default("currency") or "INR",
		"basis": BASIS,
		"warnings": warnings,
		"considered": len(projects),
		"work_orders_on_site": _work_order_count(),
	}


def _sales_order_totals(ids):
	"""Released tonnage per project: one row per project, from one query.

	`total_weight` is ERPNext's own line weight (`weight_per_unit × qty`). The drawing
	items carry `weight_per_unit` from the parts list, so the sum reproduces the PO's
	finish weight — on the live site it ties out to the ordered MT to the paise for the
	three released projects.
	"""
	if not ids:
		return {}

	rows = frappe.db.sql(
		"""
		select
			so.project                           as project,
			count(distinct so.name)              as orders,
			coalesce(sum(soi.total_weight), 0)    as kg,
			coalesce(sum(soi.amount), 0)          as value,
			group_concat(distinct so.fxl_lot_no)  as lots
		from `tabSales Order Item` soi
		join `tabSales Order` so on so.name = soi.parent
		where so.docstatus = 1
			and soi.parenttype = 'Sales Order'
			and so.project in %(projects)s
		group by so.project
		""",
		{"projects": tuple(ids)},
		as_dict=True,
	)

	out = {}
	for r in rows:
		lots = [x.strip() for x in str(r.get("lots") or "").split(",") if x.strip()]
		out[r.get("project")] = {
			"orders": int(r.get("orders") or 0),
			"kg": float(r.get("kg") or 0),
			"value": float(r.get("value") or 0),
			"lots": lots,
		}
	return out


def _work_order_totals(ids):
	"""Issued tonnage per project.

	A Work Order's `qty` is in the finished item's UOM, which is `Nos` for every drawing
	here — so the kilograms have to come from the BOM the order was raised on: kg per
	finished unit × qty. An item whose own stock UOM is Kg needs no BOM (its qty *is*
	the weight).

	Cancelled orders (docstatus 2) are excluded; drafts (0) count, because a work order
	that exists on paper has been "issued" for the purpose of this page.
	"""
	if not ids:
		return {}

	orders = frappe.db.sql(
		"""
		select wo.name, wo.project, wo.qty, wo.bom_no, wo.stock_uom
		from `tabWork Order` wo
		where wo.docstatus < 2 and wo.project in %(projects)s
		""",
		{"projects": tuple(ids)},
		as_dict=True,
	)
	if not orders:
		return {}

	bom_nos = tuple({o.get("bom_no") for o in orders if o.get("bom_no")})
	kg_per_unit = _bom_kg_per_unit(bom_nos)

	out = {}
	for o in orders:
		qty = float(o.get("qty") or 0)
		if (o.get("stock_uom") or "") == "Kg":
			kg = qty
		else:
			kg = qty * kg_per_unit.get(o.get("bom_no"), 0.0)
		bucket = out.setdefault(o.get("project"), {"orders": 0, "kg": 0.0})
		bucket["orders"] += 1
		bucket["kg"] += kg
	return out


def _bom_kg_per_unit(bom_nos):
	"""{bom: kg of Kg-UOM material per one finished unit}."""
	if not bom_nos:
		return {}

	rows = frappe.db.sql(
		"""
		select
			b.name      as bom,
			b.quantity  as quantity,
			coalesce(sum(case when bi.stock_uom = 'Kg' then bi.qty else 0 end), 0) as kg
		from `tabBOM` b
		join `tabBOM Item` bi on bi.parent = b.name
		where b.name in %(boms)s and bi.parenttype = 'BOM'
		group by b.name, b.quantity
		""",
		{"boms": bom_nos},
		as_dict=True,
	)

	out = {}
	for r in rows:
		per = float(r.get("quantity") or 0) or 1.0
		out[r.get("bom")] = float(r.get("kg") or 0) / per
	return out


def _work_order_count():
	try:
		return frappe.db.count("Work Order")
	except Exception:
		return 0


def summarise(projects, so_map, wo_map):
	"""Pure: projects + the two aggregate maps -> the page's rows and its totals.

	Rows are in metric tonnes, rounded to 2 dp at the end so the column arithmetic adds
	up on screen (an unrounded 0.004 t row would otherwise show 0.00 and make the totals
	look wrong by that much).
	"""
	rows = []
	for p in projects:
		order_mt = flt(p.get("fxl_order_qty_mt"))
		so = so_map.get(p["name"]) or {}
		wo = wo_map.get(p["name"]) or {}

		so_mt = flt(so.get("kg")) / 1000.0
		wo_mt = flt(wo.get("kg")) / 1000.0

		rows.append(
			{
				"id": p["name"],
				"name": p.get("project_name") or p["name"],
				"customer": p.get("customer") or "",
				"status": p.get("status") or "",
				"start": str(p.get("expected_start_date") or ""),
				"end": str(p.get("expected_end_date") or ""),
				"po": p.get("fxl_client_po_no") or "",
				"scope": p.get("fxl_transport_scope") or "",
				"order_mt": round(order_mt, 2),
				"so_mt": round(so_mt, 2),
				"so_count": int(so.get("orders") or 0),
				"lots": so.get("lots") or [],
				"so_value": round(flt(so.get("value")), 2),
				"wo_mt": round(wo_mt, 2),
				"wo_count": int(wo.get("orders") or 0),
				"balance_mt": round(max(0.0, order_mt - so_mt), 2),
				"value": round(flt(p.get("fxl_total_order_value")), 2),
			}
		)

	return rows, _totals(rows)


@frappe.whitelist()
def get_totals(filters=None):
	"""The four tonnages on their own — what the dashboard's Number Cards read.

	Splitting it out keeps a card's request to the aggregates instead of the whole table.
	"""
	return get_overview(filters)["totals"]


def _mt_card(value, suffix=""):
	"""A Number Card payload.

	Returned as an object rather than a bare float so the card formats through `Float`
	with two decimals: with `show_full_number` on, a bare float would render `2636.66`
	while every figure on the page reads `2,636.66`.
	"""
	return {"value": round(value or 0, 2), "fieldtype": "Float", "precision": 2, "suffix": suffix}


@frappe.whitelist()
def number_card_ordered_mt(filters=None):
	return _mt_card(get_totals()["order_mt"])


@frappe.whitelist()
def number_card_released_mt(filters=None):
	return _mt_card(get_totals()["so_mt"])


@frappe.whitelist()
def number_card_issued_mt(filters=None):
	return _mt_card(get_totals()["wo_mt"])


@frappe.whitelist()
def number_card_balance_mt(filters=None):
	return _mt_card(get_totals()["balance_mt"])


def _totals(rows):
	order_mt = sum(r["order_mt"] for r in rows)
	so_mt = sum(r["so_mt"] for r in rows)
	wo_mt = sum(r["wo_mt"] for r in rows)
	return {
		"projects": len(rows),
		"order_mt": round(order_mt, 2),
		"so_mt": round(so_mt, 2),
		"wo_mt": round(wo_mt, 2),
		"balance_mt": round(max(0.0, order_mt - so_mt), 2),
		"value": round(sum(r["value"] for r in rows), 2),
		"so_value": round(sum(r["so_value"] for r in rows), 2),
		"so_count": sum(r["so_count"] for r in rows),
		"wo_count": sum(r["wo_count"] for r in rows),
		"lots": sum(len(r["lots"]) for r in rows),
		"released_pct": round(100.0 * so_mt / order_mt, 2) if order_mt else 0.0,
	}


def flt(value, precision=6):
	"""`frappe.utils.flt`, inlined: `summarise` is imported by tests with a frappe stub."""
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0
