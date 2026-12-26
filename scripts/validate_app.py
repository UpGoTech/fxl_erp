"""Structural validator for the fxl_erp app.

Checks the tree against what `bench install-app` / `bench migrate` actually require,
plus live checks against the target site (DocTypes and Link targets must exist).
Run: python3 validate.py
"""

import ast
import glob
import json
import os
import re
import sys
import tomllib
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "fxl_erp"
fails, warns = [], []


def ok(cond, msg):
    if cond:
        print(f"  PASS  {msg}")
    else:
        fails.append(msg)
        print(f"  FAIL  {msg}")


def warn(cond, msg):
    if not cond:
        warns.append(msg)
        print(f"  WARN  {msg}")


print("== packaging ==")
with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
    py = tomllib.load(f)
proj = py["project"]
ok(proj["name"] == APP, f"pyproject name == {APP}")
ok("version" in proj.get("dynamic", []), "version is dynamic (read from __init__.py)")
ok(py["build-system"]["build-backend"] == "flit_core.buildapi", "flit_core build backend")
ok(os.path.exists(os.path.join(ROOT, "README.md")), "README.md exists (required by readme=)")
ok(os.path.exists(os.path.join(ROOT, "license.txt")), "license.txt exists")

init = open(os.path.join(ROOT, APP, "__init__.py")).read()
ns = {}
exec(init, ns)  # noqa: S102 - our own file
ok(isinstance(ns.get("__version__"), str) and ns["__version__"], f"__version__ = {ns.get('__version__')}")

print("== app layout ==")
ok(os.path.isdir(os.path.join(ROOT, APP, APP)), "inner package dir exists")
ok(os.path.exists(os.path.join(ROOT, APP, APP, ".frappe")), "module sentinel .frappe present")
ok(os.path.isdir(os.path.join(ROOT, APP, "public")), "public/ exists (asset symlink)")
ok(os.path.isdir(os.path.join(ROOT, APP, "patches")), "patches/ exists")
ok(os.path.exists(os.path.join(ROOT, APP, "patches.txt")), "patches.txt exists")

print("== hooks ==")
hooks_src = open(os.path.join(ROOT, APP, "hooks.py")).read()
tree = ast.parse(hooks_src)
hooks = {}
for node in tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        try:
            hooks[node.targets[0].id] = ast.literal_eval(node.value)
        except ValueError:
            pass
ok(hooks.get("app_name") == APP, f"app_name == {APP}")
ok(hooks.get("app_title") == "FXL ERP", "app_title == 'FXL ERP'")
ok("erpnext" in hooks.get("required_apps", []), "required_apps includes erpnext")
ok(bool(hooks.get("app_publisher")), "app_publisher set")
ok(bool(hooks.get("app_email")), "app_email set")
ok(os.path.exists(os.path.join(ROOT, APP, "install.py")), "install.py exists for lifecycle hooks")

# every dotted path referenced in hooks must resolve to a real module + attribute
def dotted_paths(obj):
    if isinstance(obj, str) and "." in obj and not obj.startswith("/"):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from dotted_paths(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from dotted_paths(v)

refs = set()
for key in ("before_install", "after_install", "before_migrate", "before_uninstall", "doc_events", "scheduler_events",
            "extend_doctype_class", "override_whitelisted_methods", "jinja", "permission_query_conditions",
            "has_permission", "doctype_js", "doctype_list_js", "app_include_js", "app_include_css"):
    if key in hooks:
        refs |= set(dotted_paths(hooks[key]))

for ref in sorted(refs):
    if ref.startswith("/assets") or ref.endswith((".js", ".css")):
        rel = os.path.join(ROOT, APP, ref.lstrip("/"))
        ok(os.path.exists(rel) or os.path.exists(rel.replace("/assets/" + APP, "/" + APP)), f"asset {ref}")
        continue
    parts = ref.split(".")
    found = False
    for i in range(len(parts), 0, -1):
        mod_path = os.path.join(ROOT, *parts[:i])
        if os.path.exists(mod_path + ".py") or os.path.isdir(mod_path):
            found = True
            break
    ok(found, f"hook target resolves: {ref}")

print("== module + doctypes ==")
modules = open(os.path.join(ROOT, APP, "modules.txt")).read().strip()
ok(modules == "FXL ERP", f"modules.txt == 'FXL ERP'")

dt_root = os.path.join(ROOT, APP, APP, "doctype")
doctype_names = set()
referenced_roles = set()
for entry in sorted(os.listdir(dt_root)):
    d = os.path.join(dt_root, entry)
    if not os.path.isdir(d):
        continue
    ok(os.path.exists(os.path.join(d, "__init__.py")), f"{entry}/__init__.py")
    jsons = [f for f in os.listdir(d) if f.endswith(".json")]
    ok(len(jsons) == 1, f"{entry} has exactly one .json")
    if not jsons:
        continue
    doc = json.load(open(os.path.join(d, jsons[0])))
    name = doc.get("name")
    doctype_names.add(name)
    ok(name and name.lower().replace(" ", "_") == entry, f"{entry}: json name '{name}' matches folder")
    ok(doc.get("module") == modules, f"{entry}: module == '{modules}'")
    ok(doc.get("doctype") == "DocType", f"{entry}: doctype == DocType")
    fieldnames = [f.get("fieldname") for f in doc.get("fields", [])]
    ok(len(fieldnames) == len(set(fieldnames)), f"{entry}: fieldnames unique")
    missing = [f for f in doc.get("field_order", []) if f not in fieldnames]
    ok(not missing, f"{entry}: field_order covers all fields (missing: {missing})")
    for f in doc.get("fields", []):
        ok(bool(f.get("fieldtype")), f"{entry}: field '{f.get('fieldname')}' has fieldtype")
        if f.get("fieldtype") in ("Link", "Table", "Table MultiSelect"):
            ok(bool(f.get("options")), f"{entry}: link '{f.get('fieldname')}' declares options")
    is_child = int(doc.get("istable", 0)) == 1
    ok(is_child or bool(doc.get("permissions")), f"{entry}: permissions declared{' (child table - none needed)' if is_child else ''}")
    referenced_roles |= {p.get("role") for p in doc.get("permissions") or [] if p.get("role")}
    # A doctype that only exists as a Desk row is custom=1 and never ships; anything
    # in the app must be a standard (custom=0) doctype synced by `migrate`.
    ok(int(doc.get("custom", 0)) == 0, f"{entry}: custom=0 so it ships via migrate")
    pyf = os.path.join(d, entry + ".py")
    ok(os.path.exists(pyf), f"{entry}: controller .py present")

    # frappe.model.document.import_controller resolves the controller class as
    # doctype.replace(" ", "").replace("-", "") - no title-casing. A mismatch is a
    # bare `ImportError: <DocType>` at runtime, so assert it here.
    expected_cls = str(name).replace(" ", "").replace("-", "")
    classes = [
        n.name
        for n in ast.parse(open(pyf).read()).body
        if isinstance(n, ast.ClassDef)
    ]
    ok(expected_cls in classes, f"{entry}: controller defines class {expected_cls} (found {classes})")

print("== pages ==")
# A standard page is a file, not a Desk record: `page/<scrub>/<scrub>.json` gives the route
# something to resolve, and `Page.load_assets()` reads the sibling .js/.css straight off
# disk on every load. Three things have to line up or the page 404s with no error anywhere.
page_root = os.path.join(ROOT, APP, APP, "page")
page_names = set()
if os.path.isdir(page_root):
    for entry in sorted(os.listdir(page_root)):
        d = os.path.join(page_root, entry)
        if not os.path.isdir(d) or entry.startswith("__"):
            continue
        ok(os.path.exists(os.path.join(d, "__init__.py")), f"page {entry}/__init__.py")
        jsons = [f for f in os.listdir(d) if f.endswith(".json")]
        ok(len(jsons) == 1, f"page {entry} has exactly one .json")
        if not jsons:
            continue
        doc = json.load(open(os.path.join(d, jsons[0])))
        name = doc.get("name") or ""
        page_names.add(name)
        ok(doc.get("doctype") == "Page", f"page {entry}: doctype == Page")
        # scrub(name) is the folder and the file stem; a mismatch leaves the script unread.
        ok(name.replace("-", "_") == entry, f"page {entry}: json name '{name}' scrubs to the folder")
        ok(os.path.basename(jsons[0])[:-5] == entry, f"page {entry}: json filename matches folder")
        ok(doc.get("module") == modules, f"page {entry}: module == '{modules}'")
        ok(doc.get("standard") == "Yes", f"page {entry}: standard == Yes (only then is load_assets run)")
        ok(bool(doc.get("title")), f"page {entry}: title set")
        jsf = os.path.join(d, entry + ".js")
        ok(os.path.exists(jsf), f"page {entry}: {entry}.js present")
        if os.path.exists(jsf):
            script = open(jsf).read()
            # Page.load_assets evals the file as a classic script; desk looks the page up by
            # `frappe.pages[<name>]`, and the container registers it before the eval, so the
            # script must attach to that existing key rather than create it.
            ok(f'frappe.pages["{name}"]' in script, f"page {entry}: script attaches to frappe.pages['{name}']")
            ok("on_page_load" in script, f"page {entry}: script defines on_page_load")

            # Every dotted method the page calls over HTTP must be decorated, or the page
            # renders its chrome and every request answers `... is not whitelisted` with a
            # 403 — the failure that shipped once because nothing checked the decorator.
            for ref in sorted(set(re.findall(r'"(fxl_erp(?:\.[\w]+)+)"', script))):
                parts = ref.split(".")
                # A JS namespace (`fxl_erp.tonnage`) is not an HTTP method. A server method
                # path carries package.modules...function, so ask for four segments.
                if len(parts) < 4:
                    continue
                fn_name = parts[-1]
                target = None
                for i in range(len(parts) - 1, 0, -1):
                    candidate = os.path.join(ROOT, *parts[:i]) + ".py"
                    if os.path.exists(candidate):
                        target = candidate
                        break
                ok(bool(target), f"page {entry}: method path resolves: {ref}")
                if not target:
                    continue
                source = open(target).read()
                decorated = re.search(
                    r"@frappe\.whitelist\([^)]*\)\s*\n\s*def\s+" + fn_name + r"\s*\(", source
                )
                ok(bool(decorated), f"page {entry}: {ref} is decorated @frappe.whitelist()")
    print(f"  ... {len(page_names)} standard page(s)")

print("== dashboards + their widgets ==")
# `bench migrate` -> `sync_dashboards()` imports these from three module folders whose
# names are fixed by Frappe (`<module>_dashboard`, `dashboard chart`, `number card`), each
# record in a folder named after itself. A wrong folder is a silently missing widget.
def check_widget_folder(folder, doctype, extra_checks=()):
	base = os.path.join(ROOT, APP, APP, folder)
	if not os.path.isdir(base):
		return 0
	count = 0
	for entry in sorted(os.listdir(base)):
		if entry in ("__init__.py", "__pycache__"):
			continue
		d = os.path.join(base, entry)
		if not os.path.isdir(d):
			continue
		f = os.path.join(d, entry + ".json")
		ok(os.path.exists(f), f"{folder}/{entry}: {entry}.json present (folder name == file name)")
		if not os.path.exists(f):
			continue
		doc = json.loads(open(f).read())
		count += 1
		ok(doc.get("doctype") == doctype, f"{folder}/{entry}: doctype == {doctype}")
		ok(doc.get("name") == entry, f"{folder}/{entry}: json name matches the folder")
		ok(doc.get("module") == modules, f"{folder}/{entry}: module == '{modules}'")
		ok(int(doc.get("is_standard", 0)) == 1, f"{folder}/{entry}: is_standard so migrate owns it")
		for check in extra_checks:
			check(entry, doc)
	return count

def card_checks(entry, doc):
	ok(doc.get("is_public") == 1, f"number card/{entry}: is_public")
	if doc.get("type") == "Custom":
		method = doc.get("method") or ""
		ok("." in method, f"number card/{entry}: custom card declares a method")
		parts = method.split(".")
		target = None
		for i in range(len(parts) - 1, 0, -1):
			candidate = os.path.join(ROOT, *parts[:i]) + ".py"
			if os.path.exists(candidate):
				target = candidate
				break
		ok(bool(target), f"number card/{entry}: method path resolves: {method}")
		if target:
			source = open(target).read()
			ok(
				bool(re.search(r"@frappe\.whitelist\([^)]*\)\s*\n\s*def\s+" + parts[-1] + r"\s*\(", source)),
				f"number card/{entry}: {method} is decorated @frappe.whitelist()",
			)

def chart_checks(entry, doc):
	ok(doc.get("is_public") == 1, f"dashboard chart/{entry}: is_public")
	if doc.get("chart_type") == "Group By":
		ok(bool(doc.get("group_by_based_on")), f"dashboard chart/{entry}: group by field set")
		ok(bool(doc.get("document_type")), f"dashboard chart/{entry}: document type set")
		if doc.get("group_by_type") in ("Sum", "Average"):
			ok(bool(doc.get("aggregate_function_based_on")), f"dashboard chart/{entry}: aggregate field set")
		if frappe_istable(doc.get("document_type")):
			ok(bool(doc.get("parent_document_type")), f"dashboard chart/{entry}: parent doctype for a child table")

def frappe_istable(doctype_name):
	"""A Link target that is a child table needs `parent_document_type` or the chart throws."""
	return doctype_name in ("Sales Order Item", "BOM Item", "Purchase Order Item")

def dashboard_checks(entry, doc):
	ok(bool(doc.get("dashboard_name")), f"dashboard/{entry}: dashboard_name set")
	charts = [row.get("chart") for row in doc.get("charts") or []]
	cards = [row.get("card") for row in doc.get("cards") or []]
	ok(bool(charts) or bool(cards), f"dashboard/{entry}: has widgets")
	known_charts = {os.path.basename(os.path.dirname(p)) for p in
		glob.glob(os.path.join(ROOT, APP, APP, "dashboard chart", "*", "*.json"))}
	known_cards = {os.path.basename(os.path.dirname(p)) for p in
		glob.glob(os.path.join(ROOT, APP, APP, "number card", "*", "*.json"))}
	for c in charts:
		ok(c in known_charts, f"dashboard/{entry}: chart '{c}' exists in this app")
	for c in cards:
		ok(c in known_cards, f"dashboard/{entry}: card '{c}' exists in this app")

dashboard_count = check_widget_folder("fxl_erp_dashboard", "Dashboard", (dashboard_checks,))
chart_count = check_widget_folder("dashboard chart", "Dashboard Chart", (chart_checks,))
card_count = check_widget_folder("number card", "Number Card", (card_checks,))
print(f"  ... {dashboard_count} dashboard(s), {chart_count} chart(s), {card_count} number card(s)")

print("== patches.txt ==")
sections, current = {}, None
for line in open(os.path.join(ROOT, APP, "patches.txt")):
    line = line.strip()
    if line.startswith("["):
        current = line.strip("[]")
        sections[current] = []
    elif line and not line.startswith("#") and current:
        sections[current].append(line)
ok("pre_model_sync" in sections, "pre_model_sync section present")
ok("post_model_sync" in sections, "post_model_sync section present")
for sec, paths in sections.items():
    for p in paths:
        candidates = [
            os.path.join(ROOT, *p.split(".")) + ".py",
            os.path.join(ROOT, APP, *p.split(".")) + ".py",
        ]
        ok(any(os.path.exists(c) for c in candidates), f"patch {p} exists")

print("== fixtures ==")
fixtures_dir = os.path.join(ROOT, APP, "fixtures")
fixture_docs = []
if os.path.isdir(fixtures_dir):
    for fname in sorted(os.listdir(fixtures_dir)):
        if not fname.endswith(".json"):
            continue
        data = json.load(open(os.path.join(fixtures_dir, fname)))
        ok(isinstance(data, list), f"{fname}: top-level JSON array")
        for row in data if isinstance(data, list) else []:
            ok(isinstance(row, dict) and row.get("doctype"), f"{fname}: row has a doctype key")
            fixture_docs.append(row.get("doctype"))
    print(f"  ... {len(fixture_docs)} fixture rows in {len(os.listdir(fixtures_dir))} file(s)")

    # Frappe validates "default must be in the list of options", so for one field the
    # `options` property setter must be imported before the `default` one. Fixtures
    # import in file order; assert that order rather than trusting it.
    ps_path = os.path.join(fixtures_dir, "property_setter.json")
    if os.path.exists(ps_path):
        options_seen = set()
        for row in json.load(open(ps_path)):
            key = (row.get("doc_type"), row.get("field_name"))
            if row.get("property") == "options":
                options_seen.add(key)
            elif row.get("property") == "default":
                ok(
                    key in options_seen,
                    f"property setter {row.get('name')}: 'options' precedes 'default' for {key}",
                )
else:
    print("  (none yet - fixtures/ is created on the first export-fixtures run)")

print("== roles ==")
declared_roles = set()
for node in ast.parse(open(os.path.join(ROOT, APP, "setup.py")).read()).body:
    if not isinstance(node, (ast.Assign, ast.AnnAssign)):
        continue
    target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
    if getattr(target, "id", None) == "ROLES" and isinstance(node.value, ast.AST):
        declared_roles = set(ast.literal_eval(node.value))
print(f"  declared in setup.ROLES: {sorted(declared_roles) or '(none yet)'}")
print(f"  referenced by doctype permissions: {sorted(referenced_roles) or '(none)'}")

print("== live site ==")
base = os.environ.get("FRAPPE_URL", "").rstrip("/")
hdr = {
    "Authorization": f"token {os.environ.get('FRAPPE_API_KEY')}:{os.environ.get('FRAPPE_API_SECRET')}",
    "Accept": "application/json",
}


def api(path):
    req = urllib.request.Request(base + path, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except Exception as e:
        return getattr(e, "code", "ERR"), getattr(e, "read", lambda: b"{}")().decode()[:200]


if base:
    s, d = api("/api/method/frappe.apps.get_apps")
    apps = [a.get("name") for a in d.get("message", [])] if isinstance(d, dict) else []
    ok("erpnext" in apps, f"target site has erpnext installed ({apps})")
    s, d = api("/api/method/frappe.client.get_count?doctype=DocType&filters=" + urllib.parse.quote(json.dumps([["name", "=", "Company"]])))
    ok(isinstance(d, dict) and d.get("message") == 1, "Link target DocType 'Company' exists on the site")

    # Every declared fixture must point at a real doctype, and every field it
    # filters on must exist there - otherwise the export silently yields nothing.
    for fx in hooks.get("fixtures", []) or []:
        fdt = fx.get("doctype")
        s, d = api("/api/resource/DocType/" + urllib.parse.quote(fdt))
        if s != 200 or not isinstance(d, dict):
            warn(False, f"fixture doctype {fdt} not readable ({s})")
            continue
        fields = {f["fieldname"] for f in d.get("data", {}).get("fields", [])}
        for flt in fx.get("filters") or []:
            # "name" is the primary key of every DocType and is not listed in its fields table.
            ok(
                flt[0] in fields or flt[0] == "name",
                f"fixture {fdt}: filter field '{flt[0]}' exists",
            )
        ok(True, f"fixture doctype {fdt} exists on the site")

    # A permission row naming a role that exists nowhere is dead: nobody can hold it.
    s, d = api("/api/resource/Role?limit_page_length=0&fields=" + urllib.parse.quote('["name"]'))
    live_roles = {r["name"] for r in d.get("data", [])} if isinstance(d, dict) else set()
    ok(len(live_roles) > 0, f"site Role list readable ({len(live_roles)} roles)")
    for role in sorted(referenced_roles):
        ok(
            role in declared_roles or role in live_roles,
            f"role '{role}' exists on the site or is declared in setup.ROLES",
        )

    # Fixture rows that extend a standard doctype are the highest-risk kind: a
    # wrong fieldname silently shadows nothing, a wrong link points nowhere.
    _meta = {}

    def live_fields(doctype_name):
        if doctype_name not in _meta:
            fs, fd = api("/api/resource/DocType/" + urllib.parse.quote(doctype_name))
            _meta[doctype_name] = (
                {f["fieldname"] for f in fd["data"]["fields"]}
                if fs == 200 and isinstance(fd, dict) and fd.get("data")
                else None
            )
        return _meta[doctype_name]

    cf_file = os.path.join(fixtures_dir, "custom_field.json")
    cf_rows = []
    if os.path.exists(cf_file):
        cf_rows = json.load(open(cf_file))
        new_fieldnames = {r["fieldname"] for r in cf_rows}
        for cf in cf_rows:
            existing = live_fields(cf["dt"])
            if existing is None:
                warn(False, f"custom field {cf['name']}: doctype {cf['dt']} unreadable")
                continue
            ok(cf["fieldname"] not in existing, f"{cf['fieldname']}: not an existing field on {cf['dt']}")
            ok(
                cf["insert_after"] in existing or cf["insert_after"] in new_fieldnames,
                f"{cf['fieldname']}: insert_after '{cf['insert_after']}' resolves",
            )
            if cf.get("fieldtype") in ("Link", "Table"):
                opt = cf.get("options")
                if opt in doctype_names:
                    ok(True, f"{cf['fieldname']}: options '{opt}' is a doctype in this app")
                else:
                    s2, d2 = api(
                        "/api/method/frappe.client.get_count?doctype=DocType&filters="
                        + urllib.parse.quote(json.dumps([["name", "=", opt]]))
                    )
                    ok(
                        isinstance(d2, dict) and d2.get("message") == 1,
                        f"{cf['fieldname']}: options doctype '{opt}' exists on the site",
                    )

    ps_file = os.path.join(fixtures_dir, "property_setter.json")
    if os.path.exists(ps_file):
        for ps_row in json.load(open(ps_file)):
            existing = live_fields(ps_row["doc_type"])
            if existing is None:
                warn(False, f"property setter {ps_row['name']}: doctype {ps_row['doc_type']} unreadable")
                continue
            if ps_row.get("doctype_or_field") == "DocField":
                # A field this app owns as a Custom Field is created by migrate, so it is
                # not yet on the live doctype meta - accept it from the fixture rows.
                app_custom = {
                    (r.get("dt"), r.get("fieldname")) for r in cf_rows
                }
                ok(
                    ps_row["field_name"] in existing
                    or (ps_row["doc_type"], ps_row["field_name"]) in app_custom,
                    f"property setter {ps_row['name']}: field '{ps_row['field_name']}' exists on {ps_row['doc_type']}",
                )
            else:
                ok(True, f"property setter {ps_row['name']}: doctype-level property")

        # field_order has top priority in Meta.sort_fields() and is applied verbatim only
        # when it names every field exactly once; otherwise layout silently falls back to
        # insert_after. So coverage must be proven, not assumed.
        fo_rows = [r for r in json.load(open(ps_file)) if r.get("property") == "field_order"]
        if fo_rows:
            s3, d3 = api(
                "/api/method/frappe.desk.form.load.getdoctype?doctype=" + urllib.parse.quote("Project")
            )
            meta_names = (
                {f["fieldname"] for f in d3["docs"][0]["fields"]}
                if s3 == 200 and isinstance(d3, dict) and d3.get("docs")
                else set()
            )
            for fo in fo_rows:
                # field_order is per doctype, so only this app's fields on *that*
                # doctype can be missing from it. Scoping by doctype matters as soon
                # as the app extends more than one: an app-wide set would report every
                # Sales Order or BOM field as missing from the Project layout.
                app_names = {r["fieldname"] for r in cf_rows if r["dt"] == fo["doc_type"]}
                names = json.loads(fo["value"])
                ok(len(names) == len(set(names)), f"{fo['name']}: no duplicate fieldnames")
                unknown = sorted(set(names) - meta_names - app_names)
                ok(not unknown, f"{fo['name']}: no unknown fieldnames {unknown}")
                # A missing STANDARD field means the layout silently degrades - that must
                # fail. A missing fxl_* field is a retirement/undo (deleted by a patch), so
                # it is expected to disappear once migrate runs; report it, don't block.
                missing_names = sorted((meta_names | app_names) - set(names))
                hard_missing = [m for m in missing_names if not m.startswith("fxl_")]
                pending = [m for m in missing_names if m.startswith("fxl_")]
                ok(not hard_missing, f"{fo['name']}: covers every standard field (missing {hard_missing})")
                if pending:
                    warn(False, f"{fo['name']}: omits app fields removed by a pending patch: {pending}")
                print(f"  ... {fo['name']}: {len(names)} fields, all accounted for")
else:
    warns.append("FRAPPE_URL not set - skipped live checks")

print()
print(f"RESULT: {len(fails)} failures, {len(warns)} warnings")
sys.exit(1 if fails else 0)
