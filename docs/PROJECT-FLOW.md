# FabriXcel document flow — Customer PO → Project

FabriXcel is a fabrication company. A customer PO arrives (PDF + PO number) and is
immediately a **Project**; production, billing and milestones hang off that project.

Delivered in `fxl_erp` version 0.1.0, all as code: 16 Custom Fields + 4 Property
Setters as fixtures, one child DocType, a `Project` doc_event, and `public/js/project.js`.

## Numbering

| | |
|---|---|
| Project name | `FXL001`, `FXL002`, … |
| Mechanism | Property Setter changes `Project.naming_series` options to `FXL.###` (Project already auto-names from `naming_series`) |
| Why `FXL.###` gives `FXL001` | Frappe's `make_autoname` docstring: *"ABC.#### creates a series ABC0001"* — the dot is a separator, not part of the name |
| Series row | created on first use by `getseries()`; nothing to seed |
| Existing projects | none on the site, so nothing to backfill. If projects existed, they would keep their `PROJ-####` names |

`fxl_erp.overrides.project.ensure_naming_series()` backfills the field if a document is
created by import or script and the default never lands.

## Field map (all on Project, all prefixed `fxl_`)

| Field | Type | Notes |
|---|---|---|
| `fxl_client_po_no` | Data | Client PO number; in standard filter |
| `fxl_client_po_file` | Attach | The incoming PO PDF |
| `fxl_project_description` | Small Text | Scope of work |
| `fxl_order_qty` | Float | Quantity as ordered |
| `fxl_order_uom` | Select | `KG` / `MT`, default KG |
| `fxl_order_qty_mt` | Float, read-only, hidden | Order Qty **always in MT** (`qty_in_kg / 1000`, 3 dp) — this is the column the list view shows |
| `fxl_rate_per_kg` | Currency | Quoted rate, always per KG |
| `fxl_order_value` | Currency, read-only | `qty_in_kg × rate_per_kg` |
| `fxl_gst_rate` | Percent | default 18 |
| `fxl_gst_amount` | Currency, read-only | `order_value × gst_rate / 100` |
| `fxl_total_order_value` | Currency, read-only | **Total Order Value (Including GST)** = value + GST |
| `fxl_transport_scope` | Select | `Customer Scope` / `FXL Scope` |
| `fxl_billing_address` | Link → Address | Address doc, not free text, so GST place-of-supply stays derivable |
| `fxl_shipping_address` | Link → Address | |
| `fxl_payment_milestones` | Table → FXL Payment Milestone | Payment schedule |

Reused rather than duplicated:

- `customer` — already on Project.
- `expected_start_date` / `expected_end_date` — relabelled **Start Date** / **End Date**
  by Property Setter, so ERPNext's own project timeline still works.

Not added because ERPNext already has them: status, company, cost center, notes.

## Hidden on Project (FXL does not use them)

Hidden at meta level by Property Setter (`hidden = 1`) — the columns and any existing
data remain, nothing is deleted, and the fields come back by deleting the setter.

| Tab | Hidden |
|---|---|
| Details | From Template (`project_template`), Priority, Department, % Complete Method, Estimated Cost, Default Cost Center, the **Accounting** section, Company, Is Active (`is_active`), % Completed (`percent_complete`) |
| Tasks | the whole tab (`tasks_tab`) + `tasks_html` |
| Customer | Sales Order |
| Costing | the whole tab (`costing_tab`) |
| More Info | the whole tab (`users_tab`) + its contents (`users_section`, `users`, `copied_from`) |

**To bring any of them back later:** delete the matching `Project-<field>-hidden`
Property Setter (or commit a version without it) and run `migrate`. Nothing is
dropped, so no data is at risk either way.

Also hidden: the now-empty `column_break_5` and `column_break_accounting` so no blank
gutters are left behind.

Tab-level hiding is real, not cosmetic: `frappe.ui.form.Tab.refresh()` checks
`df.hidden` and removes the tab from the visible tab list; a tab left with no visible
section also hides itself.

**Project Description moved** under Project Name in the Details tab (`insert_after`
changed to `project_name`). A custom field's position is applied from `insert_after`
when the field row is created, and fixtures are re-imported by delete-and-insert on
every `migrate`, so the move lands without a patch.

**Company stays correct while hidden.** `Project.company` drives currency and cost
centre, so a blank one would break later billing. `ensure_company()` fills it from the
user default or `Global Defaults.default_company` — read from the site, never
hardcoded in the app.

## Form layout (tabs)

| Tab | Contents |
|---|---|
| **Overview** | ERPNext dashboard (untouched) |
| **Details** | Project Name \| Project Number · Customer \| Client PO Number \| Client PO (PDF) · Order Qty \| Order UOM \| Rate \| Order Value · GST Rate \| GST Amount \| Total Order Value · Project Type \| Status · **Timeline**: Start Date \| End Date |
| **Billing and Shipping** | Transport Scope, Billing Address, Shipping Address — one per row |
| **Payment Milestones** | the milestone table (moved out of the Customer tab) |
| **Notes** | the standard `notes` field (moved) |
| **Connections** | untouched |
| hidden | Tasks, Costing, More Info (the old Customer tab), plus the individual fields listed above |

### Rows need Section Breaks, not Column Breaks

Frappe lays a form out as **tab → section → column**: fields *stack vertically* inside
the current column, and a Column Break only starts the next column. So a Column Break
alone gives you two tall columns, never a row.

A row of two fields therefore needs its own **Section Break** (blank label) to reset the
grid, with a Column Break between its fields. Each row in Details is:

| Section | Columns |
|---|---|
| (auto, after the tab) | col1: Project Name, Customer · col2: Project Number, Client PO Number (8/12) · col3: Client PO (PDF) (3/12) |
| `fxl_sec_r3` | col1: GST Rate, Order Qty · col2: Order UOM, GST Amount · col3: Rate, Total Order Value · col4: Order Value |
| `section_break_18` (Timeline) | col1: Start Date, Project Type · col2: End Date, Status |
| `fxl_billing_tab` first row | Transport Scope |
| `fxl_sec_billing` | Billing Address \| Shipping Address |

This is the layout confirmed by FabriXcel on 2026-12-16 from a `tools/form-builder.html`
export. Note it deliberately groups GST Rate above Order Qty and puts Project Type/Status
inside Timeline — that is the agreed arrangement, not an accident to "fix".
The parked row sections (`fxl_sec_r2`, `fxl_sec_r4`, `fxl_sec_r5`) and their column breaks
sit at the end of the order, hidden, exactly as the export specified.

`scripts/simulate_layout.py` renders this prediction from the fixtures before any
migrate — that is what caught the original mistake.

Retired in this change: `customer_details` and `section_break0` (the old Customer/Notes
section headers, now empty) and `fxl_payment_section` (its Milestones tab supersedes it)
are hidden rather than deleted, so nothing is dropped.

## List view (default columns)

The Project list is part of the app, not a per-user Desk setting. The default columns
ship as a `List View Settings` fixture (record name `Project`) — the only global place
Frappe stores list columns and widths — so every user and every new site gets the same
layout. It is scoped in `hooks.py` by record name because `List View Settings` has no
`module` field.

| # | Column | Field | Width |
|---|---|---|---|
| 1 | Project Name | `project_name` | 370 |
| 2 | ID | `name` | 85 |
| 3 | Customer | `customer` | 300 |
| 4 | Order Qty (MT) | `fxl_order_qty_mt` | 140 |
| 5 | Total Value | `fxl_total_order_value` | 165 |
| 6 | End Date | `expected_end_date` | 120 |
| 7 | Status | `status_field` | 105 |

The title field (`Project.title_field = project_name`) is always the first (Subject) column
in Frappe's list; the saved `fields` order is matched against the columns Frappe builds,
so the ID column lands right after it. Putting ID first would mean clearing `title_field`,
which changes every Project link to show `FXL0nn` instead of the project name.
`in_list_view` Property Setters for these six fields ship with the fixture so the default
columns do not depend on a Desk edit.

Widths are set explicitly (px) so long project and customer names are not truncated.

**Existing rows:** `fxl_order_qty_mt` is backfilled by `patches/v0_5/backfill_order_qty_mt.py`.
Because `sync_fixtures()` runs *after* the `[post_model_sync]` patches, the Custom Field
(and its column) does not exist yet when the patch runs — so the same function is also
wired to `after_migrate` in `hooks.py`, which is the first point where the column is
guaranteed. It is idempotent and only writes rows whose value disagrees.

**Why a stored field instead of a formatter:** projects are quoted in both KG and MT,
so `fxl_order_qty` on its own is ambiguous in a list — and no read-only display trick
survives sorting, filtering or export. `fxl_order_qty_mt` is a real, hidden, read-only
column filled by `compute_qty_mt()` on every save (and mirrored in `public/js/project.js`
while typing), so the list, exports and reports all read one number in MT.

## Payment milestones

Child table `FXL Payment Milestone`:

| Field | Type |
|---|---|
| milestone | Select: `Advance`, `RM Advance`, `Black Inspection`, `Final Invoice` |
| percentage | Percent of order value |
| amount | Currency, read-only, computed |
| expected_date | Date |
| remarks | Small Text |

Rules: every milestone's `amount = order_value × percentage / 100`; the schedule may
not total more than 100% (`frappe.throw`).

## Calculation authority

- **Server** — `fxl_erp.overrides.project.validate` via `doc_events`, so API and import
  writes are computed too. This is authoritative.
- **Client** — `public/js/project.js` (wired by `doctype_js`) keeps the figures live
  while typing; same MT→KG rule.

## Things to confirm with the business

1. **Milestone shape** — shipped as a table with percentages. If "payment milestone" was
   meant as a single stage field on the project rather than a schedule, it collapses to
   one Select.
2. **GST** — rate defaults to 18 and the amount is rate × value (exclusive). If rates
   are per-item or HSN-driven, this moves to a tax template instead.
3. **Addresses** — Link to Address. If they want free text (e.g. copied from the PO),
   these become Small Text.
4. **Order Qty unit** — currently one figure with a KG/MT switch (MT ×1000 for value).
   If a PO has mixed line items, this becomes a lines table.
