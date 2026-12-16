# Using the form builder

`tools/form-builder.html` — open it in a browser (or via GitHub Pages once enabled).
It renders the Project form as Frappe will, and exports the layout as JSON.

## The one idea that explains everything

Frappe builds a form as **tab → section → column**:

- a **Tab** holds sections
- a **Section** is one **row**
- a **Column Break** starts the next column *within that row*
- plain fields **stack vertically** inside their column

So a row of two fields = a Section Break, then field, Column Break, field. A Column
Break on its own does **not** make a row — it makes a second column, and everything after
it keeps stacking there. (This is what broke the 0.3.0 layout.)

## Preview vs edit

**Preview like the form** (on by default) hides the editing chrome so the canvas looks
like the real form: no dashed boxes, no column headers, no fieldnames. Uncheck it to get
the drag handles, the `×` buttons and the section labels back.

The horizontal rules between rows in the real form come from the **border of each Section
Break**. To keep the rows but drop the lines, the app sets `hide_border = 1` on every row
section — that is why the shipped form has no rules between the Details rows.

## Columns

Every column is a drop zone, including an empty one — an empty column shows
*"empty column — drop a field here"* and highlights blue while you drag over it.
Dropping a field on a column appends it to that column.

Dragging the **column** header moves the column break itself. That re-splits the row, so
fields change which column they fall into — the same thing Frappe does when a break moves.

## The four buttons
| Button | What it does |
|---|---|
| **+ Row** | inserts a blank **Section Break** after the selected item — this is how you start a new row, or push a field onto its own line |
| **+ Column** | inserts a **Column Break** after the selected item — puts the next field beside the current one |
| **+ Field** | creates a **new field** (asks label, type, options). It will not exist on the site until the export is implemented in the app |
| **×** | removes an item from the layout |

Drag anything to reorder. `⇔` cycles the width (6 → 4 → 3 → 12 → 2 → 8), `🚫` hides,
`✎` renames a label, `Ctrl+Z` undoes.

## Why × does not delete

Frappe ignores the **entire** layout if `field_order` is missing even one field. So ×
**parks** the item at the end of the list, hidden. It disappears from the form but stays
in the export. To bring it back, unhide it and drag it where you want it.

## Worked example — Billing and Shipping

Wanted: row 1 = Transport Scope, row 2 = Billing Address | Shipping Address.

1. Click **Transport Scope**.
2. **+ Row** — a blank section lands after it. Everything below is now row 2.
3. Click **Billing Address**.
4. **+ Column** — Shipping Address moves beside it.

That is exactly what `fxl_sec_billing` / `fxl_cb_billing` do in the shipped layout.

## Exporting

**Export JSON** gives `field_order`, `hidden`, `columns`, `labels`, `new_fields`, plus a
`problems` list. `new_fields` lists every row / column break / field you added, which is
what I implement in the app. Send the JSON back and it becomes one commit.
