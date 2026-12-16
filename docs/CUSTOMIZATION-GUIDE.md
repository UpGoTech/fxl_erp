# Customisation guide

Rules for changing anything on the FabriXcel site. The goal is that a fresh bench
plus `git pull` + `bench migrate` reproduces production exactly — no click-configured
state that exists only on one server.

## 1. Never patch `erpnext` or `frappe`

The framework and ERPNext apps stay pristine, so `bench update` never conflicts.
Everything below is how to extend them from `fxl_erp` instead.

## 2. Where a change belongs

| Change | Where | Why |
|---|---|---|
| New field on a standard DocType | `Custom Field` **fixture** | Survives upgrades; no schema fork |
| Change a standard field's property (label, default, hidden, read-only, options) | `Property Setter` **fixture** | Same, and reversible |
| Small client-side behaviour | `Client Script` fixture, or `public/js/*.js` + `doctype_js` hook | Fixture is editable from Desk; file is versioned and testable |
| Server-side logic on a standard DocType | `extend_doctype_class` (preferred) or `doc_events` | Subclass keeps ERPNext's own methods working |
| Replace an ERPNext whitelisted method | `override_whitelisted_methods` | Keeps the route, swaps the implementation |
| New business object | DocType under `fxl_erp/fxl_erp/doctype/` | Real schema, real permissions, real migrations |
| Report | `Report` fixture (query/script report) or `fxl_erp/fxl_erp/report/` | Script reports live in code and get tests |
| Print format | `Print Format` fixture | Versioned HTML, no rebuild needed |
| Notification / workflow | `Notification` / `Workflow` fixture | Reproducible, reviewable in git |
| One-off data fix or backfill | patch in `fxl_erp/patches/` + entry in `patches.txt` | Runs once per site, in order, tracked in `Patch Log` |
| Permission rules | `permission_query_conditions` / `has_permission` hooks | Evaluated per user, no DB forks |

If a change cannot be expressed any of these ways, that is a design smell — raise it
before writing code.

## 3. Every fixture carries the module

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

## 4. Patches, not manual SQL

Anything that has to touch existing rows ships as a patch:

```bash
bench --site <site> make-patch --app fxl_erp
```

Name it for the intent, keep it idempotent (guard on `db.exists` / `has_column`),
and never edit a patch after it has run in production — add a new one.

## 5. Settings, not hardcoded constants

Company names, warehouses, toggles and thresholds belong on `FXL ERP Settings`, not
in module-level constants. Production has one company today; the app must not assume
that in six months.

## 6. Code conventions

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

## 7. Release checklist

1. `bench --site <site> migrate` on a staging site, watch for errors.
2. `bench --site <site> run-tests --app fxl_erp`.
3. `bench build --app fxl_erp` if JS/CSS changed.
4. Bump `__version__` in `fxl_erp/__init__.py` for anything non-trivial.
5. Push to `main`; production pulls and migrates.
