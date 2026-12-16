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
| `fxl_client_po_no` | Data | **Customer PO Number**; in standard filter |
| `fxl_client_po_file` | Attach | Client PO (PDF) — the incoming PO |
| `fxl_order_qty` | Float | Quantity as ordered |
| `fxl_order_uom` | Select | `KG` / `MT`, default KG |
| `fxl_rate_per_kg` | Currency | Label **Rate**; always per KG (description says so) |
| `fxl_order_value` | Currency, read-only | **Order Value (W/o GST)** = qty_in_kg × rate |
| `fxl_gst_rate` | Percent | default 18 |
| `fxl_gst_amount` | Currency, read-only | order value × rate / 100 |
| `fxl_total_order_value` | Currency, read-only | **Total Order Value (Including GST)** = value + GST |
| `fxl_transport_scope` | Select | `Customer Scope` / `FXL Scope` |
| `fxl_billing_address` | Link → Address | Address doc, not free text, so GST place-of-supply stays derivable |
| `fxl_shipping_address` | Link → Address | |
| `fxl_payment_milestones` | Table → FXL Payment Milestone | Payment schedule |

`fxl_project_description` was **removed** in 0.3.0 (it was a custom field, so it is
deleted, not hidden). Fixtures never prune, so the removal ships as a patch —
`fxl_erp/patches/v0_3/remove_project_description.py` — which drops the field and its
column. Re-adding it means a new field and a new commit; the old values are gone.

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
| **Details** | Project Name \| Project Number · Customer \| Customer PO Number · Order Qty \| Order UOM \| Rate \| Order Value (W/o GST) · GST Rate \| GST Amount \| Total Order Value (Including GST) · Project Type \| Status · **Timeline** section: Start Date \| End Date · Client PO (PDF) at the bottom |
| **Billing and Shipping** | Transport Scope, Billing Address, Shipping Address — one per row |
| **Payment Milestones** | the milestone table (moved out of the Customer tab) |
| **Notes** | the standard `notes` field (moved) |
| **Connections** | untouched |
| hidden | Tasks, Costing, More Info (the old Customer tab), plus the individual fields listed above |

### How standard fields were moved

`customer` and `notes` belong to ERPNext, so `insert_after` cannot reposition them —
that only applies to custom fields. The layout is therefore driven by a **DocType-level
`field_order` Property Setter**, which `Meta.sort_fields()` treats as its highest
priority and applies verbatim *only when it names every field exactly once*. Ours lists
all 90 fields (87 standard + 3 new Tab Breaks).

If that list ever falls out of step with the doctype, Frappe silently drops back to
`insert_after` ordering — the layout would look wrong with no error. `validate_app.py`
therefore asserts the list is duplicate-free, contains no unknown fieldnames, and covers
every field in live meta plus this app's custom fields.

Retired in this change: `customer_details` and `section_break0` (the old Customer/Notes
section headers, now empty) and `fxl_payment_section` (its Milestones tab supersedes it)
are hidden rather than deleted, so nothing is dropped.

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
