# New DocType — what a single commit delivers

Standing agreement: when I ship a new DocType it arrives **complete** — schema,
views, permissions, naming series and roles — in one commit, delivered by `bench
get-app` + `bench migrate`. Nothing is left for you to click in Desk.

Developer mode is off, so every item below is a file in this repo. There is no
Desk → git path for a doctype (`DISALLOWED_FIXTURE_DOCTYPES` refuses `DocType`).

## Files in the commit

```
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>.json        schema + permissions + views
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>.py          controller (class <DocType w/o spaces>)
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>.js          form behaviour (optional)
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>_list.js     list view behaviour (optional)
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>_calendar.js calendar view (optional)
fxl_erp/fxl_erp/doctype/<scrub>/<scrub>_kanban.js   kanban view (optional)
fxl_erp/fxl_erp/doctype/<scrub>/test_<scrub>.py     tests
fxl_erp/fxl_erp/doctype/<scrub>/__init__.py         empty
fxl_erp/setup.py                                    ROLES tuple, if new roles are needed
fxl_erp/fixtures/role.json                          only if roles were added in Desk
```

`<scrub>` is `frappe.scrub(name)` — lower snake case. The controller class is
`name.replace(" ", "").replace("-", "")`, **not** title-cased (`FXL Item` →
`FXLItem`). The validator asserts both.

The JS files are picked up automatically: `frappe.desk.form.meta.FormMeta` loads
`<scrub(name)>.js`, `_list.js`, `_kanban.js`, `_calendar.js`, `_tree.js`, `.css` and
`_list.html` from the doctype folder. No hook wiring needed.

## Views

| View | How it is delivered |
|---|---|
| **List** | `in_list_view: 1` on up to ~5 columns, `title_field`, `search_fields`, `sort_field`/`sort_order`, `in_standard_filter` for filters; `_list.js` for indicators/bulk actions |
| **Form** | field order + `Section Break` / `Column Break` in `field_order` and `fields`; `depends_on` / `mandatory_depends_on` / `read_only_depends_on` for conditional state; `.js` for `refresh`, buttons, field events |
| **Filters / search** | `search_fields`, `in_global_search`, `show_title_field_in_link`, `search_index` |
| **Calendar / Kanban / Tree** | set `"calendar": 1` / `"kanban": 1` / `is_tree` in the JSON + the matching JS file |

## Naming series

- `"autoname": "naming_series:"` in the JSON.
- A field `naming_series` of type `Select`, `options` = the series patterns
  (newline-separated, e.g. `FXL-ITM-.#####` / `FXL-ITM-.YYYY.-.#####`), `default` = the
  first one, `hidden` only if you want it fixed.
- **Nothing is seeded.** `frappe.model.naming.getseries()` inserts the `tabSeries` row
  on first use, so a fresh server starts at 00001 automatically.
- For a plain autoincrement instead: `"autoname": "FXL-ITM-.#####"`.

## Permissions

One row per role per level, in the doctype JSON. Frappe's `validate_permissions`
(hard rules, a violation aborts `migrate`):

- at least one of read/write/create/submit/cancel/select/delete set per row;
- only **one** rule per `(role, permlevel, if_owner)` combination;
- `permlevel: 0` must exist for a role before any higher `permlevel` row for it;
- `cancel` requires `submit`; `submit`/`cancel`/`amend` require `write`;
  `import` requires `create`.

Shape per role:

```json
{"role": "FXL Manager", "permlevel": 0, "read": 1, "write": 1, "create": 1, "delete": 1, "report": 1, "export": 1, "share": 1, "print": 1, "email": 1}
```

Field-level restriction is a `permlevel: 1` row over fields carrying `"permlevel": 1`.
`if_owner: 1` restricts a row to the document's owner.

## Custom roles

Two mechanisms, both required for different reasons:

1. **`fxl_erp/setup.py::ROLES`** — code. `ensure_roles()` runs from `before_install`
   *and* `before_migrate`; `before_migrate` executes before `sync_all()`, so the role
   row exists before the doctype's permission rows are validated. Add a role here and
   every site gets it on the next `migrate`.
2. **`Role` fixture** (`role_name like FXL%`) — captures any role you create in Desk,
   so a role made by hand still reaches git via `export-fixtures`.

Roles created by `ensure_roles()` get `desk_access: 1`. If a role must be
desk-less (website-only), say so — I will set `desk_access: 0`.

`scripts/validate_app.py` fails the build when a doctype's permission row names a role
that is neither in `ROLES` nor present on the live site, so a dead permission row
cannot ship.

## Tests

`test_<scrub>.py` with at minimum: creation with required fields, one assertion per
custom validation rule, and one for each naming series pattern if there is more than
one.

## What I need from you per DocType

1. Name (and whether it is submittable — affects cancel/submit permissions).
2. Fields: label, type, options for links, which are mandatory, which show in list.
3. Numbering: pattern and whether it resets yearly.
4. Roles: names, and what each may do (read only / create+write / full).
5. Any server rule: what must be true when it is saved or submitted.

Missing answers get a defensible default (no `if_owner`, `System Manager` full access,
controller with no custom validation) and I will state which defaults I used.
