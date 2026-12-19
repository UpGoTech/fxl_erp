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
	console.log("[fxl_steel] script loaded");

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


	// A grid column only renders when its docfield carries `in_list_view`, and even then
	// the desk has been seen to drop columns it should show. This dialog does not depend
	// on the grid at all: one toolbar button lists every steel row in the document with
	// its length, width and pieces, and writes them all back at once. On a drawing with
	// thirty parts that is also simply the faster way to work.
	function rows_of(frm, parentfield) {
		return (frm.doc[parentfield] || []).filter((row) => row.item_code);
	}

	function open_rows_dialog(frm, child, parentfield) {
		const rows = rows_of(frm, parentfield);
		if (!rows.length) {
			frappe.show_alert({ message: __("Add the parts or materials first."), indicator: "orange" });
			return;
		}

		const codes = [...new Set(rows.map((row) => row.item_code))];
		frappe.db
			.get_list("Item", {
				filters: { name: ["in", codes] },
				fields: [
					"name",
					"item_name",
					"fxl_material_form",
					"fxl_dimensional",
					"fxl_thickness_mm",
					"fxl_kg_per_m",
					"fxl_density_gpcc",
					"fxl_section_family",
				],
				limit_page_length: 0,
			})
			.then((items) => {
				const spec = {};
				(items || []).forEach((i) => (spec[i.name] = i));
				const steel = rows.filter((row) => spec[row.item_code] && spec[row.item_code].fxl_dimensional);

				if (!steel.length) {
					frappe.show_alert({
						message: __("None of these rows is a plate or a section."),
						indicator: "orange",
					});
					return;
				}

				const body = steel
					.map((row) => {
						const s = spec[row.item_code] || {};
						const is_plate = s.fxl_material_form === "Plate";
						const detail = is_plate
							? `${flt(s.fxl_thickness_mm)} mm`
							: `${s.fxl_section_family || ""} ${flt(s.fxl_kg_per_m)} kg/m`;
						return `<tr data-name="${frappe.utils.escape_html(row.name)}" data-item="${frappe.utils.escape_html(row.item_code)}" data-plate="${is_plate ? 1 : 0}">
							<td style="padding:4px 6px">${frappe.utils.escape_html(row.part_name || row.part_number || row.item_name || "")}</td>
							<td style="padding:4px 6px"><b>${frappe.utils.escape_html(row.item_code)}</b></td>
							<td style="padding:4px 6px;color:var(--text-muted)">${frappe.utils.escape_html(detail)}</td>
							<td style="padding:4px 6px"><input class="form-control input-sm fxl-l" type="number" step="0.01"
								value="${flt(row.fxl_dim_l_mm) || ""}" style="width:88px"></td>
							<td style="padding:4px 6px">${
								is_plate
									? `<input class="form-control input-sm fxl-w" type="number" step="0.01"
										value="${flt(row.fxl_dim_w_mm) || ""}" style="width:88px">`
									: '<span class="text-muted">—</span>'
							}</td>
							<td style="padding:4px 6px"><input class="form-control input-sm fxl-p" type="number" step="1"
								value="${cint(row.fxl_pcs) || ""}" style="width:70px"></td>
							<td style="padding:4px 6px;text-align:right" class="fxl-kg">${flt(row.fxl_wt_total) ? frappe.format(row.fxl_wt_total, { fieldtype: "Float", precision: 3 }) : "—"}</td>
						</tr>`;
					})
					.join("");

				const dialog = new frappe.ui.Dialog({
					title: __("Dimensions — {0}", [__(frm.meta.fields.find((d) => d.fieldname === parentfield)?.label || parentfield)]),
					size: "large",
					fields: [
						{
							fieldtype: "HTML",
							fieldname: "table",
							options: `<div style="max-height:60vh;overflow:auto">
								<table class="table table-sm" style="font-size:12px;margin:0">
									<thead><tr>
										<th>${__("Part")}</th><th>${__("Item")}</th><th>${__("Spec")}</th>
										<th>${__("Length (mm)")}</th><th>${__("Width (mm)")}</th>
										<th>${__("Pcs")}</th><th style="text-align:right">${__("kg")}</th>
									</tr></thead>
									<tbody>${body}</tbody>
								</table>
								<p class="text-muted" style="font-size:11px;margin-top:8px">
									${__("kg/pc = L × W × T × density for a plate, or length × kg/m for a section. Leave pieces blank to keep the current count.")}
								</p>
							</div>`,
						},
					],
					primary_action_label: __("Apply"),
					primary_action() {
						const jobs = [];
						dialog.fields_dict.table.$wrapper.find("tbody tr").each((_i, tr) => {
							const $tr = $(tr);
							const name = $tr.attr("data-name");
							const code = $tr.attr("data-item");
							const s = spec[code] || {};
							const is_plate = $tr.attr("data-plate") === "1";
							const length = flt($tr.find(".fxl-l").val());
							const width = is_plate ? flt($tr.find(".fxl-w").val()) : 0;
							const pcs = cint($tr.find(".fxl-p").val());
							let wt = 0;
							if (length && pcs) {
								wt = is_plate
									? (length * width * flt(s.fxl_thickness_mm) * (flt(s.fxl_density_gpcc) || 7.85)) / 1e6
									: (length / 1000) * flt(s.fxl_kg_per_m);
							}
							jobs.push(
								frappe.model.set_value(child, name, {
									fxl_dim_l_mm: length,
									fxl_dim_w_mm: width,
									fxl_pcs: pcs,
									fxl_wt_per_pc: n(wt),
									fxl_wt_total: n(pcs * wt),
								})
							);
						});
						Promise.all(jobs).then(() => {
							frm.refresh_field(parentfield);
							frappe.show_alert({ message: __("Dimensions applied."), indicator: "green" });
						});
						dialog.hide();
					},
				});

				const recalc = () => {
					dialog.fields_dict.table.$wrapper.find("tbody tr").each((_i, tr) => {
						const $tr = $(tr);
						const s = spec[$tr.attr("data-item")] || {};
						const is_plate = $tr.attr("data-plate") === "1";
						const length = flt($tr.find(".fxl-l").val());
						const width = is_plate ? flt($tr.find(".fxl-w").val()) : 0;
						const pcs = cint($tr.find(".fxl-p").val());
						const wt = length
							? is_plate
								? (length * width * flt(s.fxl_thickness_mm) * (flt(s.fxl_density_gpcc) || 7.85)) / 1e6
								: (length / 1000) * flt(s.fxl_kg_per_m)
							: 0;
						$tr.find(".fxl-kg").text(
							pcs && wt ? frappe.format(pcs * wt, { fieldtype: "Float", precision: 3 }) : "—"
						);
					});
				};

				dialog.show();
				dialog.fields_dict.table.$wrapper.on("input", "input", recalc);
			});
	}

	function attach_grid_buttons(frm) {
		const tables = (CHILD_OF[frm.doctype] || [])
			.map((child) => ({
				child,
				df: (frm.meta.fields || []).find((df) => df.fieldtype === "Table" && df.options === child),
			}))
			.filter((t) => t.df);

		tables.forEach(({ child, df }) => {
			const field = frm.fields_dict[df.fieldname];
			const grid = field && field.grid;
			if (!grid || grid.__fxl_dims_button) return;

			grid.__fxl_dims_button = true;
			const label =
				tables.length > 1 ? __("Dimensions — {0}", [__(df.label || df.fieldname)]) : __("Dimensions");
			grid.add_custom_button(label, () => {
				try {
					open_rows_dialog(frm, child, df.fieldname);
				} catch (e) {
					console.error(e);
					frappe.show_alert({ message: __("Could not open the dimensions dialog."), indicator: "red" });
				}
			});
		});
	}

	function primary_table(frm) {
		// Read the rendered fields, not the meta: the table field is what the form
		// actually built, and meta lookups have been the thing that failed silently.
		const tables = [];
		Object.values(frm.fields_dict || {}).forEach((field) => {
			const df = field && field.df;
			if (df && df.fieldtype === "Table" && (CHILD_OF[frm.doctype] || []).includes(df.options)) {
				tables.push(df);
			}
		});
		return tables;
	}

	function attach_form_button(frm) {
		const tables = primary_table(frm);
		if (!tables.length) {
			console.log("[fxl_steel] no steel table on", frm.doctype);
			return;
		}

		// The action bar is torn down and rebuilt on every refresh (refresh_header ->
		// clear_custom_buttons), and the very first refresh happens while the page is
		// still assembling. So remove-then-add on every refresh: no stale flag, no
		// duplicate, and it lands as soon as the bar exists.
		if (frm.remove_custom_button) {
			frm.remove_custom_button(__("Dimensions"));
			tables.forEach((df) =>
				frm.remove_custom_button(__(df.label || df.fieldname), __("Dimensions"))
			);
		}

		if (tables.length === 1) {
			frm.add_custom_button(__("Dimensions"), () =>
				open_rows_dialog(frm, tables[0].options, tables[0].fieldname)
			);
		} else {
			tables.forEach((df) => {
				frm.add_custom_button(
					__(df.label || df.fieldname),
					() => open_rows_dialog(frm, df.options, df.fieldname),
					__("Dimensions")
				);
			});
		}
		console.log("[fxl_steel] button on", frm.doctype, "->", tables.map((d) => d.fieldname).join(", "));
	}

	$(document).on("form-refresh", (_event, frm) => {
		if (!frm || !CHILD_OF[frm.doctype]) return;
		try {
			attach_form_button(frm);
		} catch (e) {
			console.error("[fxl_steel] form-refresh attach failed", e);
		}
	});

	Object.keys(CHILD_OF).forEach((parent) => {
		frappe.ui.form.on(parent, {
			refresh(frm) {
				console.log("[fxl_steel] refresh", frm.doctype);
				try {
					attach_form_button(frm);
					attach_grid_buttons(frm);
				} catch (e) {
					console.error("[fxl_steel] attach failed", e);
				}
			},
		});
	});

	// A form already open when the script arrives never gets another refresh.
	window.fxl_steel = {
		loaded: true,
		open_rows_dialog,
		attach: (frm) => {
			attach_form_button(frm);
			attach_grid_buttons(frm);
		},
	};
	setTimeout(() => {
		const frm = window.cur_frm;
		if (frm && CHILD_OF[frm.doctype]) {
			try {
				window.fxl_steel.attach(frm);
			} catch (e) {
				console.error("[fxl_steel] late attach failed", e);
			}
		}
	}, 1200);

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
