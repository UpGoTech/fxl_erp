# Customisation guide

Rules for changing anything on the FabriXcel site. The goal is that a fresh bench
plus `git pull` + `bench migrate` reproduces production exactly — no click-configured
state that exists only on one server.

## 1. Never patch `erpnext` or `frappe`

The framework and ERPNext apps stay pristine, so `bench update` never conflicts.
Everything below is how to extend them from `fxl_erp` instead.

## 2. Delivery model — developer mode is OFF, deliberately

FabriXcel runs `developer_mode = 0` by choice. Everything that must reach the next
server therefore has to exist **as a file in this repo**. `bench get-app` + `bench
--site <site> migrate` is the only transfer mechanism; there is no Desk→git path.

Verified against Frappe `version-16` source:

| Thing | Delivered how | Works with dev mode off? |
|---|---|---|
| New DocType | `.json` + `.py` files under `fxl_erp/fxl_erp/doctype/<name>/` | **Yes** — `migrate` syncs doctypes from app files |
| Custom Field, Property Setter, Client Script, Report (query), Print Format, Notification, Workflow | record JSON under `fxl_erp/fixtures/` | **Yes** — `migrate` → `sync_fixtures()` imports them |
| Script Report, hooks, overrides, patches | code in the app | Yes |
| A DocType built in Desk | — | **No. Never. Do not rely on it.** |

### Why a Desk-built DocType can never be shipped here

- `frappe.utils.fixtures.DISALLOWED_FIXTURE_DOCTYPES = ["DocType", "Page"]` — doctypes
  are explicitly refused as fixtures.
- Without developer mode, saving a DocType in Desk creates a **database row only**
  (`custom = 1`), writing nothing to the app folder. It will not exist on the new
  server.
- `custom = 1` also means `import_controller` returns bare `Document`: no `.py`
  controller, so no `validate()`, `on_submit()`, `on_cancel()` — no server logic.

So: **new DocTypes are authored as code by me, reviewed in the PR, and synced by
`migrate`.** Desk is for prototyping the UI idea only; the prototype must be deleted
before the real doctype lands, because a `custom = 1` row with the same name will
collide with the shipped standard doctype on `migrate`.

### Capturing a Desk prototype as a shipped record (fixtures)

This still works with developer mode off — `export_fixtures` has no dev-mode gate,
it only refuses `DocType`/`Page`:

```bash
# record built in Desk with module = FXL ERP, then on the same bench:
bench --site fxl.localhost export-fixtures --app fxl_erp
cd ~/frappe-bench/apps/fxl_erp && git add fxl_erp/fixtures && git commit -m "feat: ..."
```

Those JSON files are re-imported by `sync_fixtures()` on every `migrate`, so the
record is delivered. Until that commit exists, the record lives on one server only.

## 3. Where a change belongs

| Change | Where | Why |
|---|---|---|
| New field on a standard DocType | `Custom Field` **fixture** | Survives upgrades; no schema fork |
| Change a standard field's property (label, default, hidden, read-only, options) | `Property Setter` **fixture** | Same, and reversible |
| Small client-side behaviour | `Client Script` fixture, or `public/js/*.js` + `doctype_js` hook | Fixture is editable from Desk; file is versioned and testable |
| Server-side logic on a standard DocType | `extend_doctype_class` (preferred) or `doc_events` | Subclass keeps ERPNext's own methods working |
| Replace an ERPNext whitelisted method | `override_whitelisted_methods` | Keeps the route, swaps the implementation |
| New business object | **code**: doctype JSON + controller + test under `fxl_erp/fxl_erp/doctype/` | Only a file in the app reaches the next server |
| Report | `Report` fixture (query report) or script report under `fxl_erp/fxl_erp/report/` | Script reports live in code and get tests |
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
