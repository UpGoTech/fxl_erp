"""Painting surface area arithmetic.

Pure functions only: no frappe import, so the rules can be unit-tested with plain
``python -m unittest`` as well as inside bench (see fxl_erp/tests/test_paint_area.py).

Two inputs drive everything:

* every item carries ``fxl_area_per_unit`` — painted m² per *stock* UOM unit. Plate
  and sections are bought in kg, so their coefficient is m²/kg; a fabricated child
  bought in Nos carries m²/piece.
* every BOM line carries a quantity, so line area = qty × coefficient.

The BOM total is the sum over **leaf** rows: a line whose item has its own BOM must
not contribute, because its materials already carry the area. Getting that wrong is
the one silent error in this whole model (a 10-drawing lot with one sub-assembly
inflates the paint by the sub-assembly's share).
"""

# Steel: 7.85 kg per m² per mm of thickness. One tonne of 8 mm plate is 15.9 m²
# of surface, per face.
STEEL_DENSITY_KG_PER_M2_PER_MM = 7.85
KG_PER_MT = 1000

SIDES_BOTH = 2
SIDES_ONE = 1

# Rounding: areas are quoted to 2 dp (a painter measures in cm², an estimate in m²).
AREA_PRECISION = 2


def flt(value, default=0.0):
	"""Local float coercion so this module stays free of frappe imports."""
	if value is None or value == "":
		return default
	try:
		return float(value)
	except (TypeError, ValueError):
		return default


def plate_area_per_kg(thickness_mm, sides=SIDES_BOTH, density=STEEL_DENSITY_KG_PER_M2_PER_MM):
	"""Painted area of plate, in m² per kg.

	kg per m² = 7.85 × thickness_mm, so m² per kg = sides ÷ (7.85 × thickness).
	An 8 mm plate painted both sides is 0.0319 m²/kg; the same plate one side is
	half that. Returns 0 for a non-positive thickness rather than raising: a
	missing thickness must not stop a BOM from saving, it must show up as a zero.
	"""
	thickness = flt(thickness_mm)
	if thickness <= 0:
		return 0.0
	return flt(sides, SIDES_BOTH) / (flt(density, STEEL_DENSITY_KG_PER_M2_PER_MM) * thickness)


def section_area_per_kg(area_per_metre, weight_per_metre):
	"""Painted area of a rolled section, in m² per kg.

	Section tables publish both columns (ISA 75×75×6: 0.29 m²/m at 6.85 kg/m), so
	the coefficient is their ratio: 0.0423 m²/kg. Sections carry more surface per
	kilo than plate, which is why a section-heavy structure reads 30–45 m²/MT where
	a plate-heavy one reads 15–20.
	"""
	weight = flt(weight_per_metre)
	if weight <= 0:
		return 0.0
	return flt(area_per_metre) / weight


def line_area(qty, area_per_unit):
	"""Area of one BOM line."""
	return flt(qty) * flt(area_per_unit)


def area_per_mt(area_m2, weight_kg):
	"""Surface intensity — the sanity check that catches a wrong coefficient.

	Plate-heavy fabrication sits around 15–20 m²/MT, section-heavy 30–45. A number
	far outside that band means a coefficient, a UOM or a doubled sub-assembly.
	"""
	weight = flt(weight_kg)
	if weight <= 0:
		return 0.0
	return flt(area_m2) / (weight / KG_PER_MT)


def bom_line_area(qty, area_per_unit, is_subassembly=False):
	"""Area contributed by one submitted-BOM line.

	A sub-assembly line is expected to arrive with its area already divided per
	unit of the child, i.e. the caller passes the child's area per unit — never
	the child's total, which would multiply it by this line's qty twice.
	"""
	if is_subassembly and not flt(area_per_unit):
		return 0.0
	return line_area(qty, area_per_unit)


def sum_areas(rows, qty_key="qty", area_key="area_per_unit", skip_key=None):
	"""Sum ``qty × area`` over an iterable of dicts, optionally skipping rows."""
	total = 0.0
	for row in rows or []:
		if skip_key and row.get(skip_key):
			continue
		total += line_area(row.get(qty_key), row.get(area_key))
	return total


def creator_tree_area(rows, multiplier=1.0):
	"""Painted area of a BOM Creator tree, for one unit of the finished good.

	``rows`` are BOM Creator Item dicts with ``node_id``, ``parent_node_id``,
	``qty``, ``conversion_factor``/``stock_qty``, ``item_code``,
	``is_expandable`` and the looked-up ``area_per_unit`` / ``is_paintable``.

	``multiplier`` is how many of the finished good are being built: a design covers
	one, an order may ask for two.

	BOM Creator stores each row's quantity *per one unit of its parent*, so the
	quantity that matters for the finished good is the product along the path from
	the root. Leaves are the only rows that count: an assembly row exists so that
	its own BOM can be generated, and adding both would double the paint.

	The finished good is normally a row of its own with ``parent_node_id`` 0; a
	tree that does not carry it still works, because rows whose parent is missing
	are treated as roots.
	"""
	total = 0.0
	for row, qty_in_stock_uom, _units, _count in creator_tree_leaves(rows, multiplier):
		if not row.get("is_paintable", 1):
			continue
		total += line_area(qty_in_stock_uom, row.get("area_per_unit"))
	return total


def creator_tree_leaves(rows, multiplier=1.0):
	"""The rows that are material: ``[(row, qty, units, count)]``.

	``qty`` is in the item's stock UOM — what a coefficient or a kilogram price is
	defined against. ``units`` is how many of this row the whole tree needs, the
	product of the quantities along the path times ``multiplier``: for a sub-assembly
	row that is the number of sub-designs to explode.

	``count`` leaves this row's own quantity out — it is the number of *positions*,
	which is what a piece count means. One row is one cut piece however many kilos it
	weighs, so a plate row of 11 kg is one piece, not eleven.

	This is the one walk. Area is this list with a coefficient applied, a material
	summary is this list grouped by item, and a sub-assembly is this list of the
	child design: three views of the same arithmetic cannot then disagree.
	"""
	rows = list(rows or [])
	if not rows:
		return []

	by_node = {}
	for row in rows:
		node = row.get("node_id")
		if node is not None:
			by_node[node] = row

	children = {}
	roots = []
	for row in rows:
		parent = row.get("parent_node_id")
		node = row.get("node_id")
		if parent and parent == node:
			# Malformed row that names itself as its parent: it is neither a root
			# nor a child, so it is dropped rather than walked.
			continue
		if parent and parent in by_node:
			children.setdefault(parent, []).append(row)
		else:
			roots.append(row)

	leaves = []

	def walk(row, path_qty, seen):
		node = row.get("node_id")
		if node in seen:  # defensive: a malformed tree must not spin
			return
		seen = seen | {node}

		# Quantity of this row for one unit of the finished good.
		qty = flt(row.get("qty"), 1.0) * path_qty

		kids = children.get(node) or []
		if kids:
			for kid in kids:
				walk(kid, qty, seen)
			return

		# Leaf: this is where material actually lives.
		if not row.get("item_code") or row.get("exclude_from_bom"):
			return

		# Express the quantity in the item's stock UOM, which is what the
		# coefficient and the weight are defined against.
		uom_qty = flt(row.get("qty"))
		stock_qty = flt(row.get("stock_qty"))
		if uom_qty:
			qty_in_stock_uom = qty * (stock_qty / uom_qty if stock_qty else 1.0)
		else:
			qty_in_stock_uom = qty * flt(row.get("conversion_factor"), 1.0)

		leaves.append((row, qty_in_stock_uom, qty, path_qty))

	for root in roots:
		walk(root, flt(multiplier, 1.0), frozenset())

	return leaves


def round_area(value):
	return round(flt(value), AREA_PRECISION)
