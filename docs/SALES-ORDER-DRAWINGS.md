# Customer PO → Project → Sales Order → drawing

How a fabrication job is represented, and the rules this app enforces.

## The chain

```
Customer PO (1)  →  Project FXL### (1 per PO)  →  Sales Order (N per project)
                                                      ↓ one SO per drawing-release lot
                                                 SO line = drawing item
                                                      ↓
                                          BOM Creator (design name = item code)
                                                      ↓
                                          BOM(s) → Work Order → Job Card
                                                      ↓
                                          Delivery Note → Sales Invoice (per SO)
```

A 650 MT job is released in lots — 50 MT, 30 MT — each lot when its drawings arrive.
Every drawing in a lot is one Sales Order line, so the line count is the drawing
count and the sum of the line weights is the released tonnage.

A Sales Order never spans projects: `Sales Order.project` on the header is
authoritative, and `fxl_erp.overrides.sales_order.sync_row_project` copies it onto
every line. ERPNext leaves the line's own `project` optional, and a Delivery Note or
Sales Invoice built from a line without it drops that revenue out of the project's
totals — which is why the copy is not optional here.

`project` is now a **required** field on Sales Order (property setter
`Sales Order-project-reqd`): every order must belong to a project.

## Who owns what

| Level | Holds | Cardinality |
|---|---|---|
| Customer PO | contract: PO no, PDF, total MT, value, rate/kg, GST, milestone schedule | 1 → 1 Project |
| Project FXL### | the PO data (`fxl_client_po_no`, `fxl_order_qty_mt`, `fxl_rate_per_kg`, `fxl_payment_milestones`) | 1 → N Sales Orders |
| Sales Order | one drawing-release lot: `fxl_lot_no`, `fxl_drawing_list_rev`, the drawing lines | N → 1 Project |
| Sales Order Item | one drawing: item, qty, rate, area, `fxl_bom_creator` | 1 → 1 BOM Creator |

The Sales Order is **not** the PO of record. Project order value and the sum of its
Sales Orders are deliberately different numbers: the PO is the ceiling, the lot is
what has been released.

## Item coding

Each drawing is an item created the day the drawing arrives, code prefixed with the
project: `FXL062-46076031`. Job-scoped codes make reuse across projects structurally
impossible, which is the rule for drawing-based work.

Materials are **not** prefixed. MS plate, sections, rubber and fasteners are shared
company-wide items or procurement, stock and valuation break.

## Drawing files

The canonical file lives on the **Item** (`fxl_drawing_file`), because the item is
what the Sales Order line references and it survives a cancelled or superseded BOM
Creator. It is fetched read-only onto BOM Creator and the Sales Order line shows
`fxl_drawing_no` / `fxl_drawing_rev`.

The standard BOM Creator `design_file` field cannot hold these: its own definition
says "STEP file (.step or .stp) or CSV file", and the document parses it on save.

Two revisions exist and are separate fields: `fxl_drawing_rev` (the drawing's own
revision) and `fxl_drawing_list_rev` (the revision of the drawing list the drawing
arrived on). A list at Rev. 1 can contain drawings at Rev. 0.

## Painting area

Painted area is computed, never typed, and it is defined on the item so that one
plate coefficient serves every BOM it appears in.

* `fxl_area_per_unit` — painted m² per **stock UOM** unit. Plate and sections are
  bought in kg ⇒ m²/kg; a fabricated child bought in Nos ⇒ m²/piece.
* plate: `m²/kg = sides ÷ (7.85 × thickness_mm)` — 8 mm both faces = 0.0319 m²/kg
* section: `m²/kg = (m²/m) ÷ (kg/m)` — ISA 75×75×6 = 0.29 ÷ 6.85 = 0.0423 m²/kg
* `fxl_area_basis` records how the coefficient was measured (both faces, one face,
  all round, measured) so the assumption travels with the number.

Totals:

* `BOM Item.fxl_area_total` = qty × coefficient, so any header total is auditable.
* `BOM.fxl_paint_area_m2` = Σ rows; `BOM.fxl_area_per_mt` = area ÷ (finished weight
  in MT). Plate-heavy fabrication reads 15–20, section-heavy 30–45 — far outside that
  band means a coefficient or a UOM is wrong.
* `BOM Creator.fxl_paint_area_m2` sums the **leaf** rows of the tree, with each row's
  quantity multiplied down the path from the root, so an engineer sees the area
  before any BOM exists.
* `Sales Order Item.fxl_paint_area_m2` shows it per drawing on the order.

**A sub-assembly line contributes its own BOM's area per unit, never that BOM's
total.** The child total already includes the child quantity; reusing it as a per
unit coefficient multiplies it by the parent line quantity a second time, and with
10 drawings and one sub-assembly that error is already present on day one.

## Lot numbering

`fxl_lot_no` is filled once, from the highest existing lot number on the project plus
one. It is filled only when empty, so an amended order keeps the lot number it was
released under: the lot, not the Sales Order name, is what stays stable across an
amendment.

## Deliberately not built (yet)

* **Over-release check** — nothing stops cumulative released MT from exceeding
  `Project.fxl_order_qty_mt`. Needs a decision on warn vs block.
* **Rate derivation** — SO rates are not computed from `Project.fxl_rate_per_kg ×
  weight`; on FXL062 the ten drawings sum to ₹574.60 more than the PO because the
  drawing weights are 2.6 kg heavier than the contracted quantity, and the rounding
  rule (absorb on the last line vs force the PO value) is still open.
* **Paint as a BOM line** — litres are an estimate, not a procured material.
* **Drawing revision history** — one Attach field; superseded files live only in the
  Attachments panel. A `FXL Drawing File` child table would keep each revision.
