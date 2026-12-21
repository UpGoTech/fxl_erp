"""BOM Creator: design naming, drawing metadata and live paint area.

The BOM Creator is the engineering entry point for one drawing, so it is also the
natural place to show the painted area **before** any BOM exists: the tree already
holds every part and its quantity, so the area is computable at draft.

Design Name is the doctype's ``title_field``. Setting it to the item code means the
record reads as ``FXL062-46076031`` everywhere it is linked, instead of
``BOM-CRE-2026-00007`` — which is how the drawing is referred to on the shop floor.
"""

import frappe
from frappe.utils import flt

from fxl_erp.overrides.paint import creator_tree_area, round_area
from fxl_erp.overrides.paint_data import item_profiles


def validate(doc, method=None):
	set_design_name(doc)
	fill_part_names(doc)
	compute_paint_area(doc)


def fill_part_names(doc):
	"""Put the cut size into the Part column.

	The design tree prints ``part_name or part_number``, and the form fills ``part_name``
	from the item — so a row added in the UI reads "MS Plate E250 8 MM Thk" while the size
	it is to be cut at is invisible. Append the size once, as ``PL 8 IS 2062-E250BR -
	485x100 mm``: the thickness is already in the item name, so only the cut rectangle is
	added. A name that already carries it — or the audit string ``485X100X8`` — is left
	alone, so hand-written names survive every save.
	"""
	from fxl_erp.overrides.steel import cut_size_text

	for row in doc.get("items") or []:
		size = cut_size_text(row.get("fxl_dim_l_mm"), row.get("fxl_dim_w_mm"))
		if not size:
			continue

		name = (row.get("part_name") or "").strip()
		if size in name or (row.get("fxl_dims") or "") in name:
			continue

		base = name or row.get("item_name") or row.get("item_code") or ""
		row.part_name = (base + " - " + size).strip(" -")



def on_submit(doc, method=None):
	link_sales_order_item(doc)


def on_update_after_submit(doc, method=None):
	"""The order link is often set on a design that is already submitted.

	``fxl_sales_order`` is allow_on_submit (a reference, not a quantity), so it can be
	corrected afterwards — and when it is, the order line must learn about the design the
	same way submit would have taught it.
	"""
	link_sales_order_item(doc)


def on_cancel(doc, method=None):
	unlink_sales_order_item(doc)


def set_design_name(doc):
	"""Set the title to the item code — ``FXL062-46076031``, not the item's name.

	ERPNext populates Design Name with the *item name* when the finished good is
	chosen, so the field is only "free" once someone types over it. Both states
	count as unset here; a name that differs from the item name is left alone.
	"""
	if not doc.get("item_code"):
		return

	current = (doc.get("design_name") or "").strip()
	item_name = doc.get("item_name") or frappe.db.get_value("Item", doc.item_code, "item_name")
	if not current or current == item_name:
		doc.design_name = doc.item_code


def compute_paint_area(doc):
	"""Sum the leaf rows of the tree — assemblies carry no area of their own."""
	rows = doc.get("items") or []
	profiles = item_profiles([row.item_code for row in rows])

	payload = []
	for row in rows:
		profile = profiles.get(row.item_code) or {}
		payload.append(
			{
				"node_id": row.get("node_id"),
				"parent_node_id": row.get("parent_node_id"),
				"qty": flt(row.get("qty")),
				"stock_qty": flt(row.get("stock_qty")),
				"conversion_factor": flt(row.get("conversion_factor"), 1.0),
				"item_code": row.get("item_code"),
				"exclude_from_bom": bool(row.get("exclude_from_bom")),
				"is_paintable": 1 if profile.get("fxl_is_paintable", 1) else 0,
				"area_per_unit": flt(profile.get("fxl_area_per_unit")),
			}
		)

	doc.fxl_paint_area_m2 = round_area(creator_tree_area(payload))


def link_sales_order_item(doc):
	"""Record the design document on the Sales Order line it belongs to.

	The link lives on the SO row rather than on the BOM Creator because the line is
	where the commercial team works; the reverse pointer is ``fxl_sales_order`` on
	this document. Draft and amended Sales Orders are included on purpose: on an
	amendment the rows are recreated, and the link must be re-established.
	"""
	so_name = doc.get("fxl_sales_order")
	if not so_name or not doc.get("item_code"):
		return

	rows = frappe.get_all(
		"Sales Order Item",
		filters={"parent": so_name, "item_code": doc.item_code},
		fields=["name", "fxl_bom_creator"],
		limit_page_length=0,
	)
	for row in rows:
		if row.fxl_bom_creator == doc.name:
			continue
		frappe.db.set_value(
			"Sales Order Item", row.name, "fxl_bom_creator", doc.name, update_modified=False
		)


def unlink_sales_order_item(doc):
	"""Do not leave a cancelled design pointing at a live order line."""
	so_name = doc.get("fxl_sales_order")
	if not so_name or not doc.get("item_code"):
		return

	rows = frappe.get_all(
		"Sales Order Item",
		filters={"parent": so_name, "item_code": doc.item_code, "fxl_bom_creator": doc.name},
		fields=["name"],
		limit_page_length=0,
	)
	for row in rows:
		frappe.db.set_value("Sales Order Item", row.name, "fxl_bom_creator", None, update_modified=False)
