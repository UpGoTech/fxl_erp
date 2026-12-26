# Project tonnage overview

`/app/project-tonnage` — one screen showing, for every project, how much steel was
**ordered**, how much has been **released on a lot**, and how much has been **issued to
the shop floor**.

Three events, three documents, one denominator (metric tonnes):

| Column | Comes from | Meaning |
|---|---|---|
| **Order MT** | `Project.fxl_order_qty_mt` | the customer PO's finish weight (the stored, agreed figure) |
| **Sales Order MT** | `Σ Sales Order Item.total_weight ÷ 1000` over **submitted** orders | drawings received and a release raised — a *lot* exists |
| **Work Order MT** | `Σ Work Order qty × BOM kg per finished unit ÷ 1000`, cancelled excluded | manufacturing has been told to make it |
| **Balance MT** | Order − Sales Order (floored at 0) | still to be released |

Work order tonnage is **not** a subset of the released tonnage in the accounting sense —
it is drawn from the same project but is a separate measure of progress, so it never
reduces the balance.

## Where it lives

```
fxl_erp/fxl_erp/page/project_tonnage/
    project_tonnage.json    # the Page record: name, title, module, standard=Yes, roles
    project_tonnage.py      # get_overview() (whitelisted) + the pure arithmetic
    project_tonnage.js      # the desk page: filters, KPI strip, coverage bar, table
    project_tonnage.css     # page styles, prefixed `pt-`
```

* `get_overview()` is whitelisted at
  `fxl_erp.fxl_erp.page.project_tonnage.project_tonnage.get_overview`.
* `install.sync_pages()` imports the page JSON from `after_migrate`, for the same reason
  `sync_reports()` exists: the module walk skips standard records on a site without
  developer mode, and `import_file_by_path` is what makes the route resolve.
* The **`.js` and `.css` are read off disk on every page load** by
  `Page.load_assets()`, which inlines them into the page response. Editing them needs a
  browser reload, **not** a migrate.
* The entry point is a **Tonnage Overview** button on the Project list view
  (`public/js/project_list.js`).

## Layout, and sorting

* **Desk gives a page body no padding.** `page.scss` sets `.page-container .page-body {
  width: 100%; padding: 0 }` — the header and the filter row bring their own 15px gutter,
  so a body that does not pad itself bleeds off the window edge and clips the cards. `.pt`
  pads `0 15px 24px`, which is the same 15px the title uses, so everything lines up.
* **The table scrolls inside its own box** (`.pt-table-wrap` → `overflow-x: auto`), never
  the page. A wide table inside a body with no gutter is what pushed the footer text off
  the right edge.
* **Default sort is Project ID ascending**, the order the list view opens in — set on the
  server (`rows.sort(key=lambda r: r["id"])`) *and* as the page's initial state.
* **Every column sorts.** Clicking a header sorts the rows already on screen: the same
  column flips direction, a different one starts at its natural direction (numbers
  high-first, text A-Z), and rows with equal values fall back to Project ID. No request is
  made, so the filters, the KPIs and the totals stay exactly as they were. The active
  column carries a single caret, the others a faint `⇅`, and the cell gets `aria-sort`.

## Filters

Desk-native fields (`page.add_field`), so they look and behave like every other desk
page: Customer, Status, End Date From/To, a free-text Search over project ID and name,
and *Only With Lots*. `Clear Filters` sits in the page menu.

Customer/Status/dates are pushed into the `Project` query; search and *Only With Lots*
are applied after the aggregates are read, because they depend on sales-order data.
`considered` in the payload is how many projects the query returned, so the page can say
"3 of 17 shown".

## Rules that are easy to get wrong

* **A Nos work order's `qty` is not kilograms.** Every drawing item's stock UOM is `Nos`,
  so the kilograms come from the BOM the order was raised on (`Σ BOM Item.qty where
  stock_uom = 'Kg' ÷ BOM.quantity`). An item whose own stock UOM is `Kg` is taken at face
  value and needs no BOM.
* **`Sales Order Item.total_weight` is ERPNext's own line weight** (`weight_per_unit ×
  qty`). The drawing items carry `weight_per_unit` from the parts list, so the sum
  reproduces the PO's finish weight — it ties out to the ordered MT exactly for the
  released projects. A line with no `weight_per_unit` contributes 0.
* **Rounding happens on the row, then the totals** — otherwise a 0.004 t row displays
  0.00 and the footer appears wrong by that much.
* **The fetch method must carry `@frappe.whitelist()`.** `get_overview` is an HTTP
  method, not an internal call: without the decorator the page renders its chrome and
  every request answers `... is not whitelisted` with a 403. Two guards now exist so it
  cannot happen again — `tests/test_project_tonnage.py::TestWhitelisting` keeps a stub
  registry that behaves like `frappe.whitelisted`, and `scripts/validate_app.py` reads
  every dotted method path out of a page's `.js` and asserts the matching function in the
  `.py` is decorated. Both were proven to fail by removing the decorator.
* **The work-order query is wrapped** in `get_overview`. It is the only figure reaching
  into doctypes this app does not own (Work Order, BOM); if it breaks, the page still
  shows ordered and released tonnage and prints a warning instead of a blank dashboard.

## The dashboard board (option A)

The same four numbers are also desk dashboard widgets, so they can sit on a dashboard
without opening the page. `/desk/dashboard-view/project-tonnage` (or *Tonnage Dashboard*
in the page menu).

```
fxl_erp/fxl_erp/fxl_erp_dashboard/project-tonnage/project-tonnage.json   the board
fxl_erp/fxl_erp/number card/pt-{ordered,released,issued,balance}-mt/…    four Custom cards
fxl_erp/fxl_erp/dashboard chart/pt-ordered-by-{customer,status}/…         two Group By charts
```

`bench migrate` -> `sync_dashboards()` imports those three folders (`<module>_dashboard`,
`dashboard chart`, `number card`) on every run, with `import_file_by_path`, which
**deletes and re-inserts** the row. That is why the widgets are app files and not additions
to ERPNext's own `Project` dashboard: that record is `erpnext/projects/projects_dashboard/
project/project.json` and anything attached to it is wiped by the next deploy.

* **Cards are `type: Custom`**, so each needs a whitelisted method — `number_card_*_mt()`
  in the page module, all four over one `get_totals()`. They return an object
  (`{value, fieldtype: "Float", precision: 2}`), not a bare float: with
  `show_full_number` on, a float renders `2636.66` while the page reads `2,636.66`.
* **Charts are `Group By`**, no Python and no chart source: `Project` grouped by
  `customer` and by `status`, summing `fxl_order_qty_mt` — genuinely MT. A *released* MT
  per project bar is not expressible this way (`Sales Order Item.total_weight` is kg and a
  chart cannot divide), so that needs a custom Dashboard Chart Source; the cards carry the
  released figure meanwhile.
* ERPNext's own dashboards are untouched. Nothing here writes to `Projects`.
* **`sync_dashboards()` imports without `force`**, so it compares timestamps: editing one of
  these JSONs means bumping its `modified` beyond the row already on the site, or the
  migrate skips it and the bench keeps the old widget. The page's `.js`/`.css` have no such
  rule — they are read from disk on every load.

## Testing without a site

`fxl_erp/tests/test_project_tonnage.py` exercises the pure `summarise()` and the whole
`get_overview()` payload with `frappe` stubbed:

```
PYTHONPATH=. python3 -m unittest fxl_erp.tests.test_project_tonnage
```

The page script is checked in a browser against a desk stand-in
(`/opt/data/fxl-dash/harness*.html` in the agent workspace) with the real API payload
inlined — that is what caught `me.num`/`me.esc` being undefined inside `render()`: a
classic script eval'd by `frappe.dom.eval` scopes its own `var`s, so anything
`render()` reaches for has to be a property or an instance method, never a bare global.
