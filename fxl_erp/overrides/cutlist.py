"""Cut-size identity for a BOM line, and the arithmetic that keeps pieces whole.

The dimensional-steel model keeps *item = what the material is* and *batch = which
physical pieces exist*, so a drawing's part list is a list of **cuts**: an item plus a
length, a width (plates only) and a piece count. ERPNext's BOM Creator collapses its
design tree by ``(item_code, uom)`` before writing the BOM, which throws the cut away
and leaves one kg line per material — the shop then has weight but no size to cut to.

This module is the identity that replaces that key: :func:`cut_key` for one row,
:func:`group_cuts` for a design tree (or a BOM's rows), and :func:`allocate` for the
one place a size has to be *shared out* rather than carried — an existing document
whose quantity is being redistributed across cuts.

Everything here is pure: no ``frappe``, no database. That is deliberate — the rules are
unit-tested in ``tests/test_cutlist.py`` without a bench.
"""

from collections import OrderedDict

PRECISION = 3

# A part list sometimes prints 0.000 kg for a washer, a split pin or a strip of rubber.
# ERPNext will not keep a zero: get_bom_material_detail() does `qty or stock_qty or 1`,
# so the row would arrive on the BOM as 1 kg. Free-issue positions are therefore carried
# at the fallback weight per piece below (the FIM item's own weight_per_unit wins when
# it is set). This arithmetic is pure so it can be tested without a bench.
FREE_ISSUE_ITEM = "FIM"
FREE_ISSUE_PER_PIECE = 0.01


class Cut(dict):
	"""A merged design row.

	ERPNext passes rows around as objects (``part.item_code``) *and* as dicts
	(``row.get("item_code")``); a ``Cut`` answers both, because the plan hands it to
	code written for the other shape.
	"""

	def __getattr__(self, name):
		try:
			return self[name]
		except KeyError as exc:  # pragma: no cover - attribute errors must look normal
			raise AttributeError(name) from exc


def _num(value):
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


def _dims(row):
	"""``(length, width)`` of a row, as the identity rounds them (whole mm)."""
	return round(_num(row.get("fxl_dim_l_mm"))), round(_num(row.get("fxl_dim_w_mm")))


def cut_key(row):
	"""The identity of a BOM line: the material, its UOM and the rectangle it is cut to.

	Two design rows with the same key are the *same cut* and may be merged — the size,
	which is what a person needs on the shop floor, survives on the merged row. Two rows
	that differ only in size stay separate, which is the whole point.

	A row with no length is not a cut at all (free-issue fasteners, rubber, a packing
	strip): its identity is its own text, so each position keeps its spec and its piece
	count on its own line instead of collapsing into one anonymous material row.
	"""
	length, width = _dims(row)
	item_code, uom = row.get("item_code") or "", row.get("uom") or ""
	if not length:
		token = (
			row.get("fxl_pos_no")
			or row.get("part_number")
			or row.get("part_name")
			or row.get("description")
			or ""
		)
		return (item_code, uom, 0, 0, token)
	return (item_code, uom, length, width)


def has_cut(row):
	"""Whether this row describes an actual cut (a size and a piece count)."""
	length, width = _dims(row)
	return bool(length) and bool(int(_num(row.get("fxl_pcs"))))


def placeholder_qty(pcs, per_piece=None):
	"""Weight for a free-issue position with no weight of its own: pieces × per piece."""
	pcs = int(_num(pcs)) or 1
	return round(pcs * (_num(per_piece) or FREE_ISSUE_PER_PIECE), PRECISION)


def size_text(length_mm, width_mm=0):
	"""``4300x456 mm`` for a plate, ``4290 mm`` for a section."""
	length_mm, width_mm = round(_num(length_mm)), round(_num(width_mm))
	if not length_mm:
		return ""
	if width_mm:
		return f"{length_mm}x{width_mm} mm"
	return f"{length_mm} mm"


def _add_size(text, size):
	text = (text or "").strip()
	if not size or size in text:
		return text
	return f"{text} - {size}".strip(" -")


def group_cuts(rows):
	"""Merge design rows into cuts, keeping first-seen order.

	Returns a list of :class:`Cut`, each carrying the summed quantity and piece count,
	the per-piece weight the sum implies, and the drawing positions that landed on it
	(``fxl_pos_list``) so nothing about the merge is hidden.
	"""
	groups = OrderedDict()
	for row in rows:
		if row.get("exclude_from_bom"):
			continue
		key = cut_key(row)
		groups.setdefault(key, []).append(row)

	cuts = []
	for key, members in groups.items():
		length, width = key[2], key[3]
		first = members[0]
		cut = Cut()
		for field in _carried_fields():
			if hasattr(first, field) or isinstance(first, dict):
				cut[field] = first.get(field) if hasattr(first, "get") else getattr(first, field, None)

		qty = round(sum(_num(r.get("qty")) for r in members), PRECISION)
		pcs = sum(int(_num(r.get("fxl_pcs"))) for r in members)
		positions = []
		for row in members:
			position = (row.get("fxl_pos_no") or row.get("part_number") or "").strip()
			if position and position not in positions:
				positions.append(position)

		cut["qty"] = qty
		cut["fxl_pcs"] = pcs or None
		cut["fxl_wt_total"] = qty
		cut["fxl_wt_per_pc"] = round(qty / pcs, PRECISION) if pcs else 0.0
		cut["fxl_dim_l_mm"] = float(length)
		cut["fxl_dim_w_mm"] = float(width)
		# rows of a BOM already carry the positions that merged into them; keep those
		# when the design tree is not the source (a BOM row has no part_number)
		if positions:
			cut["fxl_pos_list"] = ", ".join(positions)
		else:
			cut["fxl_pos_list"] = cut.get("fxl_pos_list") or ""
		cut["fxl_source_row"] = first.get("name")

		size = size_text(length, width)
		cut["part_name"] = _add_size(first.get("part_name"), size)
		description = first.get("description") or first.get("item_name") or first.get("item_code") or ""
		cut["description"] = _add_size(description, size)
		cuts.append(cut)

	return cuts


def _carried_fields():
	"""Fields the merged row must keep from the row it represents."""
	return (
		"item_code",
		"item_name",
		"item_group",
		"uom",
		"conversion_factor",
		"stock_uom",
		"part_name",
		"part_number",
		"description",
		"do_not_explode",
		"bom_no",
		"is_phantom_item",
		"sourced_by_supplier",
		"fxl_dims",
		"fxl_pos_list",
	)


def allocate(total, weights):
	"""Split ``total`` across ``weights`` so the parts add back to exactly ``total``.

	Used where a document already holds one consolidated quantity and the cuts have to
	be separated again — the last part takes the rounding remainder, so the sum never
	drifts from what the voucher said.
	"""
	total = round(_num(total), PRECISION)
	weights = [max(_num(w), 0.0) for w in weights]
	if not weights:
		return []
	if len(weights) == 1:
		return [total]

	basis = sum(weights)
	if basis <= 0:
		weights = [1.0] * len(weights)
		basis = float(len(weights))

	parts = [round(total * (w / basis), PRECISION) for w in weights[:-1]]
	parts.append(round(total - sum(parts), PRECISION))
	return parts


def cuts_by_item(rows):
	"""``{item_code: [cuts]}`` for the rows of one document, order preserved."""
	grouped = OrderedDict()
	for cut in group_cuts(rows):
		grouped.setdefault(cut["item_code"], []).append(cut)
	return grouped
