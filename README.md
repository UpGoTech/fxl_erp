# FXL ERP

Customisation and configuration layer for FabriXcel's ERPNext v16 site
(`FabriXcel Private Limited`). Everything FabriXcel-specific lives in this app; the
`erpnext` app itself is never patched.

- **App name**: `fxl_erp`
- **Module**: `FXL ERP`
- **Requires**: `erpnext` (v16), enforced by `required_apps` in `hooks.py`
- **Publisher**: UpGo Technologies

## Install

On the production bench, as the bench user:

```bash
cd ~/frappe-bench

# private repo: authenticate first (PAT or deploy key)
bench get-app https://github.com/UpGoTech/fxl_erp --branch main

bench --site <site-name> install-app fxl_erp
bench --site <site-name> migrate
bench build --app fxl_erp
bench restart
```

`bench get-app` clones into `apps/fxl_erp`. The repo is private, so either add a
deploy key for the server or pass a token URL
(`https://<user>:<token>@github.com/UpGoTech/fxl_erp`), and strip the credential
from `.git/config` afterwards.

Because `required_apps = ["erpnext"]`, `install-app` fails loudly on a site without
ERPNext instead of half-installing.

### Updating an already-installed site

```bash
cd ~/frappe-bench/apps/fxl_erp && git pull
cd ~/frappe-bench && bench --site <site-name> migrate && bench restart
```

`migrate` is what syncs DocType changes, runs patches from `patches.txt`, and loads
the fixtures listed in `hooks.py`.

## What is in here

| Path | Purpose |
|---|---|
| `fxl_erp/hooks.py` | All wiring: `required_apps`, fixtures, doc events, overrides |
| `fxl_erp/install.py` | `before_install` / `after_install` / `before_uninstall` |
| `fxl_erp/patches.txt` + `fxl_erp/patches/` | Data migrations, executed once per site on `migrate` |
| `fxl_erp/fxl_erp/doctype/` | App-owned DocTypes (`FXL ERP Settings`, `FXL Payment Milestone`) |
| `fxl_erp/fixtures/` | Custom Fields + Property Setters for standard doctypes, imported by `migrate` |
| `fxl_erp/overrides/` | Document-event logic for standard doctypes (Project order values, Sales Order drawing lots, BOM Creator design names, painting area, dimensional steel) |
| `fxl_erp/setup.py` | Custom roles (`ROLES`), created before doctype sync by `ensure_roles()` |
| `fxl_erp/public/` | JS/CSS shipped to the desk |
| `scripts/validate_app.py` | Static + live check that the app is installable as-is |
| `docs/CUSTOMIZATION-GUIDE.md` | Where a given change belongs, and why |
| `docs/NEW-DOCTYPE-CHECKLIST.md` | What one commit must contain for a new DocType (views, permissions, roles, series) |
| `docs/PROJECT-FLOW.md` | Customer PO → Project: numbering, fields, milestones, calculations |
| `docs/DIMENSIONAL-STEEL.md` | Plates and sections in kg with dimensions: item vs batch, weight formulas, per-document rules |
| `docs/SALES-ORDER-DRAWINGS.md` | Project → Sales Order → drawing item → BOM Creator, and the painting-area arithmetic |
| `tools/form-builder.html` | Offline drag-and-drop designer for the Project form; exports the `field_order` JSON |

## Verify before pushing

```bash
python3 scripts/validate_app.py
```

Checks the packaging metadata, app layout (`.frappe` sentinel, `modules.txt`), every
DocType JSON, that each hook path resolves to real code, and — against the live site
— that each fixture's doctype and filter field actually exist. Exits non-zero on any
failure.

## Configuration surface

`FXL ERP Settings` (single) is the switchboard: a master `enabled` flag, a
`default_company`, free-text notes, and the dimensional-steel weight tolerances
(`fxl_weight_tolerance_pct` warn, `fxl_weight_block_pct` block). Future
customisations read from it rather than hardcoding company names or toggles.

## Licence

MIT — see `license.txt`.
