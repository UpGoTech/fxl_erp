// Dimensions for dimensional steel.
//
// Loaded desk-wide (app_include_js). Two entry points, both outside the grid rows:
//   * an action-bar button at the top of the form,
//   * a button on the grid footer, next to Add Row.
// Both open one dialog listing every steel row of the document with its length, width,
// pieces and running weight, and write them all back in one Apply.
//
// Length, Width, Pcs and kg stay as inline grid columns so the state of a row is
// readable at a glance; the button is not a column, because a button in every row
// clutters a table that already has ten columns.
//
// Movement documents (Stock Entry, Delivery Note, Sales Invoice) do NOT get the button:
// there the size comes from the batch that is picked, and ERPNext's own batch field does
// that job. Changing a length on a stock movement would contradict the batch.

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

	// Tables whose rows are derived by ERPNext rather than entered. The size belongs on the
	// design row; a material row re-collects its quantity from the tree, so offering a
	// Dimensions entry there invites work that is silently discarded.
	const DERIVED_TABLES = ["BOM Creator Material"];

	// Where the size is *entered*, and therefore where the dialog belongs.
	const ENTRY_DOCTYPES = [
		"Material Request",
		"Purchase Order",
		"Purchase Receipt",
		"Purchase Invoice",
		"Sales Order",
		"BOM Creator",
	];

	function n(value) {
		return flt(value, 3);
	}

	// Plain text, never frappe.format(): that returns markup for numbers, and these
	// values are written into the cell with .text(), so the markup would show literally.
	function kg_text(value) {
		const v = flt(value, 3);
		return v ? v.toFixed(3) : "—";
	}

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
				const steel = rows.filter((row) => {
					const s = spec[row.item_code];
					return s && (s.fxl_dimensional || s.fxl_material_form);
				});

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
						const item_description = (s.item_name || "").replace(/\s+/g, " ").trim();
						return `<tr data-name="${frappe.utils.escape_html(row.name)}" data-item="${frappe.utils.escape_html(
							row.item_code
						)}" data-plate="${is_plate ? 1 : 0}">
							<td style="padding:4px 6px"><b>${frappe.utils.escape_html(row.item_code)}</b></td>
							<td style="padding:4px 6px;max-width:340px" title="${frappe.utils.escape_html(item_description)}">
								<div class="ellipsis">${frappe.utils.escape_html(item_description.slice(0, 120))}${
									item_description.length > 120 ? "…" : ""
								}</div></td>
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
							<td style="padding:4px 6px;text-align:right" class="fxl-kg">${kg_text(row.fxl_wt_total)}</td>
						</tr>`;
					})
					.join("");

				const table_label = __(
					frm.meta.fields.find((d) => d.fieldname === parentfield)?.label || parentfield
				);

				const dialog = new frappe.ui.Dialog({
					title: __("Dimensions — {0}", [table_label]),
					size: "large",
					fields: [
						{
							fieldtype: "HTML",
							fieldname: "table",
							options: `<div style="max-height:60vh;overflow:auto">
								<table class="table table-sm" style="font-size:12px;margin:0">
									<thead><tr>
										<th>${__("Item")}</th><th>${__("Description")}</th><th>${__("Spec")}</th>
										<th>${__("Length (mm)")}</th><th>${__("Width (mm)")}</th>
										<th>${__("Pcs")}</th><th style="text-align:right">${__("kg")}</th>
									</tr></thead>
									<tbody>${body}</tbody>
								</table>
								<p class="text-muted" style="font-size:11px;margin-top:8px">
									${__("kg/pc = L × W × T × density for a plate, or length × kg/m for a section.")}
								</p>
							</div>`,
						},
					],
					primary_action_label: __("Apply"),
					primary_action() {
						const jobs = [];
						dialog.fields_dict.table.$wrapper.find("tbody tr").each((_i, tr) => {
							const $tr = $(tr);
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
								frappe.model.set_value(child, $tr.attr("data-name"), {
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
						$tr.find(".fxl-kg").text(pcs && wt ? kg_text(pcs * wt) : "—");
					});
				};

				dialog.show();
				dialog.fields_dict.table.$wrapper.on("input", "input", recalc);
			});
	}

	function primary_table(frm) {
		// The rendered fields, not the meta: the table field is what the form built.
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
		if (!ENTRY_DOCTYPES.includes(frm.doctype)) return;

		const tables = primary_table(frm).filter((df) => !DERIVED_TABLES.includes(df.options));
		if (!tables.length) return;

		// The action bar is torn down and rebuilt on every refresh, so remove-then-add:
		// no stale flag, no duplicate, and it lands as soon as the bar exists.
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
	}

	function attach_grid_buttons(frm) {
		if (!ENTRY_DOCTYPES.includes(frm.doctype)) return;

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

	function attach(frm) {
		if (!frm || !CHILD_OF[frm.doctype]) return;
		try {
			attach_form_button(frm);
			attach_grid_buttons(frm);
		} catch (e) {
			console.error("[fxl_steel] attach failed", e);
		}
	}

	// Two triggers: the document-level event fires before the per-doctype one.
	$(document).on("form-refresh", (_event, frm) => attach(frm));

	Object.keys(CHILD_OF).forEach((parent) => {
		frappe.ui.form.on(parent, {
			refresh(frm) {
				attach(frm);
			},
		});
	});

	// A form already open when the script arrives never gets another refresh.
	window.fxl_steel = { loaded: true, open_rows_dialog, attach };
	setTimeout(() => attach(window.cur_frm), 1200);
})();

// BOM Creator part details.
//
// The design tree shows Part, Item, Quantity, UOM and Amount. A row also carries a long
// name and a description that no column displays — and a free-issue row (item FIM) has
// nothing but those two to say what is actually being supplied ("Rubber 10 thick -
// 1916x941, 1 no"). The row cannot be expanded to reach them, so this dialog edits both
// for every row of the design in one pass.
(function () {
	if (window.fxl_part_details) return;
	window.fxl_part_details = true;

	const TABLE = "items";

	function escape(value) {
		return frappe.utils.escape_html(value == null ? "" : String(value));
	}

	function open(frm) {
		const rows = (frm.doc[TABLE] || []).filter((row) => row.item_code);
		if (!rows.length) {
			frappe.show_alert({ message: __("Add a part first."), indicator: "orange" });
			return;
		}

		const body = rows
			.map(
				(row) => `<tr data-name="${escape(row.name)}">
					<td style="padding:4px 6px"><b>${escape(row.item_code)}</b></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-pos"
						value="${escape(row.fxl_pos_no || "")}" placeholder="1" style="width:64px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-pn"
						value="${escape(row.part_name || "")}" style="min-width:260px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-desc"
						value="${escape(row.description || "")}" style="min-width:260px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-pcs" type="number"
						step="1" value="${cint(row.fxl_pcs) || ""}" style="width:70px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-wtpc" type="number"
						step="0.001" value="${flt(row.fxl_wt_per_pc, 3) || ""}" style="width:88px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-l" type="number"
						step="0.01" value="${flt(row.fxl_dim_l_mm) || ""}" style="width:82px"></td>
					<td style="padding:4px 6px"><input class="form-control input-sm fxl-w" type="number"
						step="0.01" value="${flt(row.fxl_dim_w_mm) || ""}" style="width:82px"></td>
					<td style="padding:4px 6px;text-align:right" class="fxl-kg">${
						flt(row.fxl_pcs) && flt(row.fxl_wt_per_pc)
							? flt(flt(row.fxl_pcs) * flt(row.fxl_wt_per_pc), 3).toFixed(3)
							: "—"
					}</td>
				</tr>`
			)
			.join("");

		const dialog = new frappe.ui.Dialog({
			title: __("Part details — {0}", [__(frm.doc.doctype)]),
			size: "extra-large",
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "table",
					options: `<div style="max-height:60vh;overflow:auto">
						<table class="table table-sm" style="font-size:12px;margin:0">
							<thead><tr>
								<th style="width:150px">${__("Item")}</th>
								<th style="width:70px">${__("Pos No")}</th>
								<th>${__("Part Name")}</th>
								<th>${__("Description")}</th>
								<th>${__("Pcs")}</th>
								<th>${__("kg/pc")}</th>
								<th>${__("L (mm)")}</th>
								<th>${__("W (mm)")}</th>
								<th style="text-align:right">${__("kg")}</th>
							</tr></thead>
							<tbody>${body}</tbody>
						</table>
						<p class="text-muted" style="font-size:11px;margin-top:8px">
							${__(
								"Pos No is the drawing position — the “Pos” column of the BOM Material Summary. Left empty, the report falls back to the Part Number. Part Name is what the tree and the part list read; for a free-issue row put the specification and piece count there, e.g. “Rubber 10 thick - 1916x941 (1 no)”. kg is qty × Pcs × kg/pc, written on Apply."
							)}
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
					const row = (frm.doc[TABLE] || []).find((r) => r.name === name) || {};
					const pos_no = ($tr.find(".fxl-pos").val() || "").trim();
					const part_name = ($tr.find(".fxl-pn").val() || "").trim();
					const description = ($tr.find(".fxl-desc").val() || "").trim();
					const pcs = cint($tr.find(".fxl-pcs").val());
					const wt_per_pc = flt($tr.find(".fxl-wtpc").val(), 3);
					const length = flt($tr.find(".fxl-l").val());
					const width = flt($tr.find(".fxl-w").val());

					const changes = {};
					if (pos_no !== (row.fxl_pos_no || "").trim()) changes.fxl_pos_no = pos_no;
					if (part_name !== (row.part_name || "").trim()) changes.part_name = part_name;
					if (description !== (row.description || "").trim()) changes.description = description;
					if (pcs !== cint(row.fxl_pcs)) changes.fxl_pcs = pcs;
					if (wt_per_pc !== flt(row.fxl_wt_per_pc, 3)) changes.fxl_wt_per_pc = wt_per_pc;
					if (length !== flt(row.fxl_dim_l_mm)) changes.fxl_dim_l_mm = length;
					if (width !== flt(row.fxl_dim_w_mm)) changes.fxl_dim_w_mm = width;
					if (pcs && wt_per_pc) changes.fxl_wt_total = flt(pcs * wt_per_pc, 3);

					if (Object.keys(changes).length) {
						jobs.push(frappe.model.set_value(row.doctype || "BOM Creator Item", name, changes));
					}
				});
				Promise.all(jobs).then(() => {
					frm.refresh_field(TABLE);
					frappe.show_alert({ message: __("Part details applied."), indicator: "green" });
				});
				dialog.hide();
			},
		});

		// Keep the row's kg in step with what is being typed, before Apply.
		dialog.fields_dict.table.$wrapper.on("input", ".fxl-pcs, .fxl-wtpc", (e) => {
			const $tr = $(e.currentTarget).closest("tr");
			const pcs = cint($tr.find(".fxl-pcs").val());
			const wtpc = flt($tr.find(".fxl-wtpc").val(), 3);
			$tr.find(".fxl-kg").text(pcs && wtpc ? (pcs * wtpc).toFixed(3) : "—");
		});

		dialog.show();
	}

	function attach(frm) {
		if (!frm || frm.doctype !== "BOM Creator" || frm.doc.docstatus === 2) return;

		// The action bar is rebuilt on every refresh: remove-then-add, never a flag, or the
		// button disappears the first time the form re-renders. It has to be a *form*
		// button: the items grid is a tree and does not take grid custom buttons, which is
		// why the first attempt at this was invisible.
		if (frm.remove_custom_button) frm.remove_custom_button(__("Part details"));
		frm.add_custom_button(__("Part details"), () => {
			try {
				open(frm);
			} catch (e) {
				console.error("[fxl_part_details]", e);
				frappe.show_alert({ message: __("Could not open the dialog."), indicator: "red" });
			}
		});
	}

	$(document).on("form-refresh", (_event, frm) => attach(frm));
	frappe.ui.form.on("BOM Creator", {
		refresh(frm) {
			attach(frm);
		},
	});
	setTimeout(() => attach(window.cur_frm), 1200);
})();
