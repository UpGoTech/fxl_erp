"""Predict the rendered Project form from the fixtures, without touching the server.

Frappe lays a form out as: tab -> section -> column. A Tab Break starts a tab, a
Section Break starts a section, a Column Break starts a new column inside the current
section, and plain fields stack vertically in the current column.

That is not intuitive (fields do NOT fill a grid row by row), and getting it wrong is
what broke the 0.3.0 layout: column breaks alone produced two tall columns instead of
rows. Run this before every layout change to see the actual result.

Usage:
    python3 scripts/simulate_layout.py            # labels from the live site if reachable
    python3 scripts/simulate_layout.py --no-live  # label from fieldnames only
"""

import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "fxl_erp"
BREAKS = {"Section Break", "Column Break", "Tab Break"}


def load(order_source="fixtures"):
    ps = json.load(open(os.path.join(ROOT, APP, "fixtures", "property_setter.json")))
    cf = {r["fieldname"]: r for r in json.load(
        open(os.path.join(ROOT, APP, "fixtures", "custom_field.json")))}
    order = json.loads([r["value"] for r in ps if r["property"] == "field_order"][0])
    hidden = {r["field_name"] for r in ps if r["property"] == "hidden"}
    hidden |= {n for n, r in cf.items() if r.get("hidden")}
    columns = {n: r["columns"] for n, r in cf.items() if r.get("columns")}
    return order, cf, hidden, columns


def live_meta():
    """Field metadata for standard AND custom fields, straight from the site."""
    base = os.environ.get("FRAPPE_URL", "").rstrip("/")
    if not base:
        return {}
    hdr = {"Authorization": f"token {os.environ.get('FRAPPE_API_KEY')}:{os.environ.get('FRAPPE_API_SECRET')}",
           "Accept": "application/json"}
    try:
        req = urllib.request.Request(
            base + "/api/method/frappe.desk.form.load.getdoctype?doctype=Project", headers=hdr)
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())
        return {f["fieldname"]: f for f in data["docs"][0]["fields"]}
    except Exception:
        return {}


def prettify(name):
    return name.replace("_", " ").title()


def simulate(order, cf, hidden, meta):
    """Yield (tab, [(section_label, [column, column...]), ...])."""
    tabs = []
    tab = None
    section = None

    def fieldtype(name):
        # custom field fixture wins, then live meta; last resort: infer from the name
        if name in cf:
            return cf[name].get("fieldtype")
        if name in meta:
            return meta[name].get("fieldtype")
        return "Tab Break" if name.endswith("_tab") else ("Column Break" if name.startswith("column_break") else None)

    def labelfor(name):
        if name in cf:
            # an explicitly blank label (None) is meaningful for section/column breaks
            return cf[name]["label"] if "label" in cf[name] else (
                meta.get(name, {}).get("label") or prettify(name))
        return meta.get(name, {}).get("label") or prettify(name)

    def new_tab(name):
        nonlocal tab, section
        tab = {"name": name, "sections": []}
        tabs.append(tab)
        section = None

    def new_section(label=""):
        nonlocal section
        if tab is None:
            new_tab("(no tab break)")     # must happen before section is built: new_tab resets it
        section = {"label": label, "columns": [[]], "hidden": False}
        tab["sections"].append(section)

    for name in order:
        row = cf.get(name, {})
        ftype = fieldtype(name)
        label = labelfor(name)
        is_hidden = name in hidden

        if ftype == "Tab Break":
            new_tab(label)
            continue
        if ftype == "Section Break":
            new_section(label)
            section["hidden"] = is_hidden
            section["name"] = name
            continue
        if ftype == "Column Break":
            if section is None:
                new_section()
            section["columns"].append([])
            continue

        if section is None:
            new_section()
        section["columns"][-1].append({"name": name, "label": label, "hidden": is_hidden,
                                       "columns": row.get("columns")})
    return tabs


def main():
    use_live = "--no-live" not in sys.argv
    order, cf, hidden, columns = load()
    meta = live_meta() if use_live else {}
    tabs = simulate(order, cf, hidden, meta)

    print(f"field_order: {len(order)} fields | field types from "
          f"{'live site' if meta else 'names only'}\n")
    for tab in tabs:
        visible_sections = [s for s in tab["sections"]
                            if any(not f["hidden"] for c in s["columns"] for f in c)]
        state = "hidden" if tab["name"] and all(
            n in hidden for s in tab["sections"] for c in s["columns"] for n in [f["name"] for f in c]) else "visible"
        head = f"▸ {tab['name']}" + ("  [tab hidden]" if state == "hidden" else "")
        if not visible_sections and state == "visible":
            head += "   (no visible fields)"
        print(head)
        for s in tab["sections"]:
            cols = [[f for f in c if not f["hidden"]] for c in s["columns"]]
            if not any(cols):
                continue
            sec_label = s["label"] or "(no label)"
            print(f"    ┌ {sec_label}")
            for i, c in enumerate(cols, 1):
                if c:
                    widths = " ".join(f"[{f['columns']}/12]" if f["columns"] else "" for f in c)
                    print(f"    │ c{i}: " + " · ".join(f["label"] for f in c) + (f"  {widths.strip()}" if widths.strip() else ""))
            print("    └")
        print()


if __name__ == "__main__":
    main()
