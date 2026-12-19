// Dimensions dialog for dimensional steel.
//
// Every row that carries a plate or a rolled section gets a "Dimensions" button.
// It opens either an entry dialog (the size being bought or required) or a picker
// (which plate / offcut is actually moving) — the two halves of the same idea: the
// item never changes, the size is recorded per line and per batch.
//
// Loaded as doctype_js for every parent document; it also registers the child-row
// handlers, because that is what a Button field inside a grid calls.

(function () {
	// parent doctype -> the child doctypes whose rows carry dimensions
	const CHILD_OF = {
		"Material Request": ["Material Request Item"],
		"Purchase Order": ["Purchase Order Item"],
		"Purchase Receipt": ["Purchase Receipt Item"],
		"Purchase Invoice": ["Purchase Invoice Item"],
		"Stock Entry": ["Stock Entry Detail"],
		"Delivery Note": ["Delivery Note Item"],
		"Sales Invoice": ["Sales Invoice Item"],
		"Sales Order": ["Sales Order Item"],
		"BOM": ["BOM Item"],
		"BOM Creator": ["BOM Creator Item", "BOM Creator Material"],
	};

	// Documents where the pieces already exist: choose a batch, don't invent a size.
	const PICK_MODE = ["Stock Entry", "Delivery Note", "Sales Invoice"];

	const WAREHOUSE_FIELD = {
		"Stock Entry": "s_warehouse",
		"Delivery Note": "warehouse",
		"Sales Invoice": "warehouse",
		"Purchase Receipt": "warehouse",
	};

	function n(value) {
		return flt(value, 3);
	}

	function kg_per_piece(spec, length, width) {
		if (!length) return 0;
		if (spec.fxl_material_form === "Plate") {
			const density = flt(spec.fxl_density_gpcc) || 7.85;
			return (flt(length) * flt(width) * flt(spec.fxl_thickness_mm) * density) / 1000000;
		}
		if (spec.fxl_material_form === "Section") {
			return (flt(length) / 1000) * flt(spec.fxl_kg_per_m);
		}
		return 0;
	}

	function load_spec(item_code) {
		return frappe.db
			.get_value("Item", item_code, [
				"item_name",
				"stock_uom",
				"fxl_material_form",
				"fxl_steel_grade",
				"fxl_thickness_mm",
				"fxl_section_family",
				"fxl_kg_per_m",
				"fxl_density_gpcc",
				"fxl_dimensional",
			])
			.then((r) => r.message || {});
	}

	function apply_values(frm, cdt, cdn, values) {
		const jobs = [];
		Object.keys(values).forEach((field) => {
			jobs.push(frappe.model.set_value(cdt, cdn, field, values[field]));
		});
		const parentfield = (locals[cdt][cdn] || {}).parentfield || "items";
		return Promise.all(jobs).then(() => frm.refresh_field(parentfield));
	}

	function open_entry_dialog(frm, cdt, cdn, spec) {
		const row = locals[cdt][cdn];
		const is_plate = spec.fxl_material_form === "Plate";
		const item_label = `${row.item_code} — ${spec.item_name || ""}`;

		const fields = [
			{
				fieldtype: "HTML",
				fieldname: "spec_html",
				options: `<div style="margin-bottom:8px;color:var(--text-muted);font-size:12px">
					${frappe.utils.escape_html(item_label)}<br>
					${is_plate
						? `Plate · ${flt(spec.fxl_thickness_mm)} mm · ${
								flt(spec.fxl_density_gpcc) || 7.85
						  } g/cc`
						: `Section ${frappe.utils.escape_html(
								spec.fxl_section_family || ""
						  )} · ${flt(spec.fxl_kg_per_m)} kg/m`}
				</div>`,
			},
			{
				fieldtype: "Float",
				fieldname: "length",
				label: "Length (mm)",
				reqd: 1,
				default: flt(row.fxl_dim_l_mm) || undefined,
				precision: 2,
				onchange: () => recalc(),
			},
		];

		if (is_plate) {
			fields.push({
				fieldtype: "Float",
				fieldname: "width",
				label: "Width (mm)",
				reqd: 1,
				default: flt(row.fxl_dim_w_mm) || undefined,
				precision: 2,
				onchange: () => recalc(),
			});
		}

		fields.push(
			{
				fieldtype: "Int",
				fieldname: "pcs",
				label: "Pieces",
				reqd: 1,
				default: cint(row.fxl_pcs) || 1,
				onchange: () => recalc(),
			},
			{
				fieldtype: "Float",
				fieldname: "wt_per_pc",
				label: "kg per Piece",
				precision: 3,
				description: "Theoretical from the dimensions — overwrite with the TC figure if it differs.",
				onchange: () => recalc(true),
			},
			{ fieldtype: "Column Break" },
			{
				fieldtype: "HTML",
				fieldname: "total_html",
				options: '<div class="fxl-dims-total" style="font-size:13px;padding-top:22px"></div>',
			}
		);

		if (frm.doctype === "Purchase Receipt") {
			fields.push(
				{ fieldtype: "Section Break", label: "Mill Certificate" },
				{
					fieldtype: "Data",
					fieldname: "heat_no",
					label: "Heat No.",
					default: row.fxl_heat_no || undefined,
				},
				{
					fieldtype: "Column Break",
				},
				{
					fieldtype: "Data",
					fieldname: "mill_tc_no",
					label: "Mill TC No.",
					default: row.fxl_mill_tc_no || undefined,
				}
			);
		}

		const dialog = new frappe.ui.Dialog({
			title: __("Dimensions"),
			fields: fields,
			primary_action_label: __("Apply"),
			primary_action(values) {
				const wt = flt(values.wt_per_pc) || kg_per_piece(spec, values.length, values.width);
				apply_values(frm, cdt, cdn, {
					fxl_dim_l_mm: flt(values.length),
					fxl_dim_w_mm: is_plate ? flt(values.width) : 0,
					fxl_pcs: cint(values.pcs),
					fxl_wt_per_pc: n(wt),
					fxl_wt_total: n(flt(values.pcs) * wt),
					fxl_heat_no: values.heat_no || row.fxl_heat_no || "",
					fxl_mill_tc_no: values.mill_tc_no || row.fxl_mill_tc_no || "",
				});
				dialog.hide();
			},
		});

		function recalc(manual_weight) {
			const values = dialog.get_values() || {};
			const wt =
				manual_weight && flt(values.wt_per_pc)
					? flt(values.wt_per_pc)
					: kg_per_piece(spec, values.length, values.width);
			if (!manual_weight) {
				dialog.set_value("wt_per_pc", n(wt));
			}
			const total = flt(values.pcs || 0) * (flt(wt) || 0);
			const pieces = cint(values.pcs || 0);
			dialog.fields_dict.total_html.$wrapper.html(
				`<div style="font-size:13px;padding-top:22px">
					<span class="text-muted">${__("Line weight")}</span><br>
					<b>${pieces} × ${frappe.format(wt || 0, { fieldtype: "Float", precision: 3 })} = ${frappe.format(
					total,
					{ fieldtype: "Float", precision: 3 }
				)} kg</b>
				</div>`
			);
		}

		dialog.show();
		recalc();
	}

	function open_pick_dialog(frm, cdt, cdn, spec) {
		const row = locals[cdt][cdn];
		const wh_field = WAREHOUSE_FIELD[frm.doctype];
		const warehouse = wh_field ? row[wh_field] : null;

		const dialog = new frappe.ui.Dialog({
			title: __("Pick the pieces — {0}", [row.item_code]),
			size: "large",
			fields: [
				{
					fieldtype: "Data",
					fieldname: "search",
					label: __("Filter by size"),
					placeholder: "1500x1200",
					onchange: () => render(),
				},
				{ fieldtype: "HTML", fieldname: "results" },
			],
		});

		function render() {
			const search = dialog.get_value("search") || "";
			dialog.fields_dict.results.$wrapper.html(
				`<div class="text-muted" style="padding:12px 0">${__("Loading…")}</div>`
			);

			frappe
				.call({
					method: "fxl_erp.overrides.steel.get_dimension_stock",
					args: { item_code: row.item_code, warehouse: warehouse || null, search: search || null },
				})
				.then((r) => {
					const rows = r.message || [];
					if (!rows.length) {
						dialog.fields_dict.results.$wrapper.html(
							`<div class="text-muted" style="padding:12px 0">${__(
								"No stock of this item{0}. Receive it first, or use the Dimensions button to type a size.",
								[warehouse ? " in " + frappe.utils.escape_html(warehouse) : ""]
							)}</div>`
						);
						return;
					}

					const body = rows
						.map((b) => {
							const pcs = cint(b.fxl_pcs);
							const avail_pcs = pcs && flt(b.balance) < flt(b.fxl_wt_per_pc) ? "" : pcs;
							return `<tr data-batch="${frappe.utils.escape_html(b.batch_no)}"
									data-l="${flt(b.fxl_dim_l_mm)}" data-w="${flt(b.fxl_dim_w_mm)}"
									data-wt="${flt(b.fxl_wt_per_pc)}" data-pcs="${avail_pcs}"
									style="cursor:pointer">
								<td><b>${frappe.utils.escape_html(b.batch_no)}</b></td>
								<td>${frappe.utils.escape_html(b.fxl_dims || "")}</td>
								<td class="text-right">${avail_pcs || ""}</td>
								<td class="text-right">${frappe.format(b.fxl_wt_per_pc || 0, {
									fieldtype: "Float",
									precision: 3,
								})}</td>
								<td class="text-right"><b>${frappe.format(b.balance || 0, {
									fieldtype: "Float",
									precision: 3,
								})}</b></td>
								<td>${frappe.utils.escape_html(b.fxl_heat_no || "")}</td>
								<td>${frappe.utils.escape_html(b.fxl_mill_tc_no || "")}</td>
							</tr>`;
						})
						.join("");

					dialog.fields_dict.results.$wrapper.html(`
						<table class="table table-sm" style="font-size:12px">
							<thead><tr>
								<th>${__("Batch")}</th><th>${__("Dimensions")}</th><th class="text-right">${__(
						"Pcs"
					)}</th><th class="text-right">${__("kg/pc")}</th><th class="text-right">${__(
						"Available kg"
					)}</th><th>${__("Heat")}</th><th>${__("Mill TC")}</th>
							</tr></thead>
							<tbody>${body}</tbody>
						</table>
						<div class="text-muted" style="font-size:11px">${__(
							"Click a row to put those pieces on this line."
						)}</div>
					`);
				});
		}

		// Delegated on the dialog body so re-rendered tables keep working.
		dialog.$wrapper.on("click", "tr[data-batch]", function () {
			const $tr = $(this);
			apply_values(frm, cdt, cdn, {
				batch_no: $tr.data("batch"),
				fxl_dim_l_mm: flt($tr.attr("data-l")),
				fxl_dim_w_mm: flt($tr.attr("data-w")),
				fxl_wt_per_pc: flt($tr.attr("data-wt")),
				fxl_pcs: cint($tr.attr("data-pcs")) || 0,
			});
			dialog.hide();
		});

		dialog.show();
		render();
	}

	function open_dialog(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row || !row.item_code) {
			frappe.show_alert({ message: __("Choose the item first."), indicator: "orange" });
			return;
		}

		load_spec(row.item_code).then((spec) => {
			if (!spec.fxl_dimensional) {
				frappe.show_alert({
					message: __("{0} is not a dimensional steel item.", [row.item_code]),
					indicator: "orange",
				});
				return;
			}

			if (PICK_MODE.includes(frm.doctype)) {
				open_pick_dialog(frm, cdt, cdn, spec);
				return;
			}
			open_entry_dialog(frm, cdt, cdn, spec);
		});
	}


	// A grid column only renders when its docfield carries `in_list_view`, and a saved
	// GridView column set (or a stale meta cache in the browser) can hide it again. The
	// toolbar button below is independent of both: it is added by this file on every
	// form refresh, so the dialog is always reachable.
	function attach_grid_buttons(frm) {
		(CHILD_OF[frm.doctype] || []).forEach((child) => {
			const table = (frm.meta.fields || []).find(
				(df) => df.fieldtype === "Table" && df.options === child
			);
			if (!table) return;

			const field = frm.fields_dict[table.fieldname];
			const grid = field && field.grid;
			if (!grid || grid.__fxl_dims_button) return;

			grid.__fxl_dims_button = true;
			grid.add_custom_button(__("Dimensions"), () => {
				const rows = grid.get_selected_children() || [];
				const row = rows[rows.length - 1];
				if (!row) {
					frappe.show_alert({
						message: __("Select the row you want to size, then press Dimensions."),
						indicator: "orange",
					});
					return;
				}
				open_dialog(frm, row.doctype, row.name);
			});
		});
	}

	Object.keys(CHILD_OF).forEach((parent) => {
		frappe.ui.form.on(parent, {
			refresh(frm) {
				try {
					attach_grid_buttons(frm);
				} catch (e) {
					console.error(e);
				}
			},
		});
	});

	// One handler per child doctype: this is what the grid Button field triggers.
	Object.values(CHILD_OF)
		.flat()
		.forEach((child) => {
			frappe.ui.form.on(child, {
				fxl_pick_dims(frm, cdt, cdn) {
					try {
						open_dialog(frm, cdt, cdn);
					} catch (e) {
						console.error(e);
						frappe.show_alert({
							message: __("Could not open the dimensions dialog."),
							indicator: "red",
						});
					}
				},
			});
		});
})();
