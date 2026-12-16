# Customisation guide

Rules for changing anything on the FabriXcel site. The goal is that a fresh bench
plus `git pull` + `bench migrate` reproduces production exactly — no click-configured
state that exists only on one server.

## 1. Never patch `erpnext` or `frappe`

The framework and ERPNext apps stay pristine, so `bench update` never conflicts.
Everything below is how to extend them from `fxl_erp` instead.

## 2. Two tracks

FabriXcel decided the split on 2026-12-16 — follow it:

| Track | Scope | How |
|---|---|---|
| **A. Existing DocTypes** | fields, property changes, client/server scripts on Sales Order, Item, Employee, Customer, … | **Fixtures in this app.** Created/edited in Desk with `module = "FXL ERP"`, then `export-fixtures`, then committed. |
| **B. Anything new** | new DocTypes, reports, print formats, dashboards, workflows | **Hand-built in Desk first**, then written into this app by developer mode and committed. |

### Why track B needs developer mode, not just Desk

A DocType built in Desk is only a database row. It does not exist in git, so it does
not exist on the production server after `git pull` + `migrate` — the site would run
fine in Desk and 404 in production.

With `developer_mode = 1` on the bench where you build, **saving** the DocType writes
`apps/fxl_erp/fxl_erp/fxl_erp/doctype/<name>/<name>.json` **and** `.py` into the app
folder, and the record is created as a standard (`custom = 0`) DocType. That is what
makes it shippable:

```bash
# on the bench where the desk changes are made (NOT production)
bench --site fxl.localhost set-config developer_mode 1
bench restart
# build in Desk -> files appear under apps/fxl_erp/fxl_erp/fxl_erp/doctype/
cd ~/frappe-bench/apps/fxl_erp && git add -A && git commit -m "feat: <what you built>"
```

Two consequences of building in Desk:

- **A doctype created with `developer_mode` off is `custom = 1`**, and
  `import_controller` returns bare `Document` for custom doctypes: it can carry no
  `.py` controller, so no `validate()` / `on_submit()` logic — only Client and Server
  Scripts. Anything with real server-side behaviour must be a standard doctype in the
  app, built with developer mode on.
- **The module must be `FXL ERP`** at creation time, or the files land in the wrong
  app folder and the doctype drops out of this app.

### Track A in practice

```bash
# build the field in Desk with module = FXL ERP, then:
bench --site fxl.localhost export-fixtures --app fxl_erp   # requires developer_mode
cd ~/frappe-bench/apps/fxl_erp && git add fxl_erp/fixtures && git commit -m "feat: ..."
```

## 3. Where a change belongs

| Change | Where | Why |
|---|---|---|
| New field on a standard DocType | `Custom Field` **fixture** (track A) | Survives upgrades; no schema fork |
| Change a standard field's property (label, default, hidden, read-only, options) | `Property Setter` **fixture** (track A) | Same, and reversible |
| Small client-side behaviour | `Client Script` fixture, or `public/js/*.js` + `doctype_js` hook | Fixture is editable from Desk; file is versioned and testable |
| Server-side logic on a standard DocType | `extend_doctype_class` (preferred) or `doc_events` | Subclass keeps ERPNext's own methods working |
| Replace an ERPNext whitelisted method | `override_whitelisted_methods` | Keeps the route, swaps the implementation |
| New business object | build in Desk (track B), committed to `fxl_erp/fxl_erp/doctype/` | Real schema, real permissions, real migrations |
| Report | build in Desk (track B), or `Report` fixture / `fxl_erp/fxl_erp/report/` | Script reports live in code and get tests |
| Print format | `Print Format` fixture | Versioned HTML, no rebuild needed |
| Notification / workflow | `Notification` / `Workflow` fixture | Reproducible, reviewable in git |
| One-off data fix or backfill | patch in `fxl_erp/patches/` + entry in `patches.txt` | Runs once per site, in order, tracked in `Patch Log` |
| Permission rules | `permission_query_conditions` / `has_permission` hooks | Evaluated per user, no DB forks |

A record that exists only in Desk — not in fixtures, not as files under
`fxl_erp/` — is **not delivered**. It will be missing on the next server, and
`bench migrate` will not recover it.

## 4. Every fixture carries the module

Any Custom Field, Property Setter, Client Script, Report, Print Format, Notification
or Workflow created for this project **must** have `module = "FXL ERP"`. The fixture
filters in `hooks.py` are scoped to that module, so a record without it silently
never reaches git — and the next server will be missing it.

The one exception is **Workflow**: it is an ERPNext doctype and has no `module`
field. Owned workflows are scoped by name instead — name them `FXL ...` (for example
`FXL Sales Order Approval`), and the `workflow_name like FXL%` filter picks them up.

Export after changing anything in Desk, in developer mode:

```bash
bench --site <site> export-fixtures --app fxl_erp
```

Then commit `fxl_erp/fixtures/*.json`.

## 5. Patches, not manual SQL

Anything that has to touch existing rows ships as a patch:

```bash
bench --site <site> make-patch --app fxl_erp
```

Name it for the intent, keep it idempotent (guard on `db.exists` / `has_column`),
and never edit a patch after it has run in production — add a new one.

## 6. Settings, not hardcoded constants

Company names, warehouses, toggles and thresholds belong on `FXL ERP Settings`, not
in module-level constants. Production has one company today; the app must not assume
that in six months.

## 7. Code conventions

- Tabs for indentation, `ruff` for lint/format (`.pre-commit-config.yaml`).
- Python 3.10+ syntax; no version-specific tricks that break on the bench's runtime.
- A DocType controller class is named `doctype.replace(" ", "").replace("-", "")` —
  **no title-casing**. For `FXL ERP Settings` that is `FXLERPSettings`, not
  `FXLErpSettings`; anything else raises a bare `ImportError: <DocType>` at runtime,
  including inside `install-app`. `scripts/validate_app.py` asserts this.
- Never load the app's own documents from `after_install` — the module map is built
  before the app is registered, so `frappe.get_single(...)` aborts the install.
- `frappe.get_doc(...)` / `frappe.get_all(...)`; no raw `frappe.db.sql` unless there is
  a measurable reason, and never with string-formatted user input.
- Every new DocType ships a test; every override ships a test that fails without it.
- Keep `hooks.py` the single map of what the app touches — if it is wired anywhere
  else, a reviewer cannot see it.

## 8. Release checklist

1. `bench --site <site> migrate` on a staging site, watch for errors.
2. `bench --site <site> run-tests --app fxl_erp`.
3. `bench build --app fxl_erp` if JS/CSS changed.
4. Bump `__version__` in `fxl_erp/__init__.py` for anything non-trivial.
5. Push to `main`; production pulls and migrates.
