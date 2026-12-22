// Copyright (c) 2026, UpGo Technologies
// Filters for the BOM Material Summary, as a cascade: Project -> Sales Order ->
// BOM Creator -> BOM. The narrowest one chosen decides the scope, so picking a project
// alone summarises every BOM Creator of every sales order of that project.
//
// Clicking a row opens the peek view: the item, and every drawing that fed its
// quantity, piece count, weight and paint area — so the summary can be traced back to
// the drawing it came from.

frappe.query_reports["BOM Material Summary"] = {
	filters: [
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			on_change: () => clear_below("project"),
		},
		{
			fieldname: "sales_order",
			label: __("Sales Order"),
			fieldtype: "Link",
			options: "Sales Order",
			get_query: () => {
				const project = frappe.query_report.get_filter_value("project");
				const filters = { docstatus: ["<", 2] };
				if (project) {
					filters.project = project;
				}
				return { filters };
			},
			on_change: () => clear_below("sales_order"),
		},
		{
			fieldname: "bom_creator",
			label: __("BOM Creator"),
			fieldtype: "Link",
			options: "BOM Creator",
			// Narrowed by project only: the designs of an older sales order carry no
			// fxl_sales_order, so filtering on it would hide them from the picker.
			get_query: () => {
				const project = frappe.query_report.get_filter_value("project");
				const filters = { docstatus: ["<", 2] };
				if (project) {
					filters.project = project;
				}
				return { filters };
			},
			on_change: () => clear_below("bom_creator"),
		},
		{
			fieldname: "bom",
			label: __("BOM"),
			fieldtype: "Link",
			options: "BOM",
			get_query: () => {
				const creator = frappe.query_report.get_filter_value("bom_creator");
				const filters = { docstatus: 1 };
				if (creator) {
					filters.bom_creator = creator;
				}
				return { filters };
			},
		},
		{
			fieldname: "free_issue_only",
			label: __("Free issue only"),
			fieldtype: "Check",
		},
	],

	onload: function (report) {
		bind_row_peek(report);
	},
};

// Choosing a level means the levels below it no longer belong to it: drop them so the
// report never mixes a project with a sales order of the previous one.
function clear_below(fieldname) {
	const order = ["project", "sales_order", "bom_creator", "bom"];
	const report = frappe.query_report;
	if (!report) {
		return;
	}

	let cleared = false;
	order.slice(order.indexOf(fieldname) + 1).forEach((field) => {
		if (report.get_filter_value(field)) {
			report.set_filter_value(field, "");
			cleared = true;
		}
	});
	if (cleared) {
		report.refresh();
	}
}

// ---------------------------------------------------------------------------------
// peek view
// ---------------------------------------------------------------------------------

function bind_row_peek(report) {
	if (report.__fxl_peek_bound) {
		return;
	}
	report.__fxl_peek_bound = true;

	const $page = report.page.wrapper;
	$page.addClass("fxl-bom-summary");
	$page.append(`
		<style>
			.fxl-bom-summary .dt-row { cursor: pointer; }
			.fxl-bom-summary .dt-row:hover { background: var(--bg-light-gray, #f4f5f6); }
		</style>
	`);

	// Delegated, so it survives every re-render of the datatable.
	$page.on("click.fxlpeek", ".dt-row", function () {
		const row = row_data(report, $(this));
		if (row) {
			open_peek(report, row);
		}
	});
}

// The datatable is rendered from report.data in order and every cell carries its
// coordinates; the item code in the first cell is the tie-breaker when they do not.
function row_data(report, $row) {
	const data = report.data || [];
	let index = $row.attr("data-row-index");

	if (index === undefined || !data[cint(index)] || !data[cint(index)].item_code) {
		const code = $row.find('.dt-cell[data-col-index="0"]').text().trim();
		index = data.findIndex((row) => row && row.item_code === code);
	}
	index = cint(index);
	return index >= 0 ? data[index] : null;
}

function open_peek(report, row) {
	frappe
		.call({
			method:
				"fxl_erp.fxl_erp.report.bom_material_summary.bom_material_summary.get_item_detail",
			args: { item_code: row.item_code, filters: report.get_values() },
		})
		.then((r) => {
			if (r.message) {
				show_peek(r.message);
			}
		});
}

function show_peek(detail) {
	const item = detail.item || {};
	const totals = detail.totals || {};
	const drawings = detail.drawings || [];

	const facts = [
		[__("Item Group"), item.item_group],
		[__("Stock UOM"), item.stock_uom],
		[__("Drawing No"), item.drawing_no],
		[__("Drawing Rev"), item.drawing_rev],
		[
			__("Paint Coefficient"),
			item.paintable
				? `${format_number(item.area_per_unit, null, 5)} m²/${item.stock_uom || "unit"}`
				: __("Not painted"),
		],
	]
		.filter(([, value]) => value !== undefined && value !== null && value !== "")
		.map(
			([label, value]) =>
				`<div class="fxl-peek-fact"><span>${label}</span><b>${frappe.utils.escape_html(
					String(value)
				)}</b></div>`
		)
		.join("");

	const kpis = [
		[__("Pieces"), format_number(totals.pieces, null, 0)],
		[__("Weight"), `${format_number(totals.weight_kg, null, 2)} kg`],
		[__("Paint Area"), `${format_number(totals.paint_area, null, 2)} m²`],
		[__("Drawings"), format_number(totals.drawings, null, 0)],
	]
		.map(([label, value]) => `<div class="fxl-peek-kpi"><span>${label}</span><b>${value}</b></div>`)
		.join("");

	const rows = drawings
		.slice()
		.sort((a, b) => b.weight_kg - a.weight_kg)
		.map((drawing) => {
			const link = frappe.utils.get_form_link("BOM Creator", drawing.drawing, true);
			return `
				<tr>
					<td>
						<a href="${link}" target="_blank">${frappe.utils.escape_html(
							drawing.design_name || drawing.drawing
						)}</a>
						<div class="fxl-peek-sub">${frappe.utils.escape_html(drawing.drawing)}</div>
					</td>
					<td class="fxl-peek-pos">${frappe.utils.escape_html(drawing.part_numbers || "-")}</td>
					<td class="num">${format_number(drawing.pieces, null, 0)}</td>
					<td class="num">${format_number(drawing.weight_kg, null, 2)}</td>
					<td class="num">${format_number(drawing.paint_area, null, 2)}</td>
				</tr>`;
		})
		.join("");

	const html = `
		<div class="fxl-peek">
			<div class="fxl-peek-head">
				<div class="fxl-peek-code">${frappe.utils.escape_html(item.item_code || "")}</div>
				<div class="fxl-peek-name">${frappe.utils.escape_html(item.item_name || "")}</div>
			</div>
			<div class="fxl-peek-facts">${facts}</div>
			<div class="fxl-peek-kpis">${kpis}</div>
			<table class="fxl-peek-table">
				<thead>
					<tr>
						<th>${__("Drawing")}</th>
						<th>${__("Positions")}</th>
						<th class="num">${__("Pieces")}</th>
						<th class="num">${__("Weight (kg)")}</th>
						<th class="num">${__("Paint Area (m²)")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
				<tfoot>
					<tr>
						<td colspan="2">${__("Total")} — ${__("each drawing at the quantity its order asks for")}</td>
						<td class="num">${format_number(totals.pieces, null, 0)}</td>
						<td class="num">${format_number(totals.weight_kg, null, 2)}</td>
						<td class="num">${format_number(totals.paint_area, null, 2)}</td>
					</tr>
				</tfoot>
			</table>
			<div class="fxl-peek-note">
				${__(
					"A row that is itself a bill is exploded into its material, so the weight here is the material the drawing actually needs."
				)}
			</div>
		</div>
		<style>
			.fxl-peek { font-size: 12px; }
			.fxl-peek-head { margin-bottom: 12px; }
			.fxl-peek-code { font-weight: 600; font-size: 14px; color: var(--text-color, #1f272e); }
			.fxl-peek-name { color: var(--text-muted, #6c7680); margin-top: 2px; }
			.fxl-peek-facts { display: flex; flex-wrap: wrap; gap: 6px 24px; margin-bottom: 12px; }
			.fxl-peek-fact span { color: var(--text-muted, #6c7680); margin-right: 6px; }
			.fxl-peek-kpis { display: flex; gap: 10px; margin-bottom: 14px; }
			.fxl-peek-kpi {
				flex: 1; padding: 8px 10px; border-radius: 6px;
				background: var(--bg-light-gray, #f4f5f6);
				border: 1px solid var(--border-color, #e2e6e9);
			}
			.fxl-peek-kpi span { display: block; color: var(--text-muted, #6c7680); font-size: 11px; }
			.fxl-peek-kpi b { font-size: 13px; color: var(--text-color, #1f272e); }
			.fxl-peek-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
			.fxl-peek-table th:nth-child(1) { width: 30%; }
			.fxl-peek-table th:nth-child(2) { width: 32%; }
			.fxl-peek-table th:nth-child(n + 3) { width: 12.6%; }
			.fxl-peek-table th, .fxl-peek-table td { box-sizing: border-box; }
			.fxl-peek-table th {
				text-align: left; font-weight: 500; color: var(--text-muted, #6c7680);
				border-bottom: 1px solid var(--border-color, #e2e6e9); padding: 6px 8px;
			}
			.fxl-peek-table td {
				padding: 6px 8px; border-bottom: 1px solid var(--border-color, #eef1f3);
				vertical-align: top; color: var(--text-color, #1f272e);
			}
			.fxl-peek-table .num { text-align: right; font-variant-numeric: tabular-nums; }
			.fxl-peek-table td:nth-child(-n + 2) { word-break: break-word; }
			.fxl-peek-table tfoot td {
				font-weight: 600; border-top: 1px solid var(--border-color, #e2e6e9);
				border-bottom: none;
			}
			.fxl-peek-sub { color: var(--text-muted, #6c7680); font-size: 11px; }
			.fxl-peek-pos { color: var(--text-muted, #6c7680); }
			.fxl-peek-note { margin-top: 10px; color: var(--text-muted, #6c7680); font-size: 11px; }
		</style>
	`;

	const dialog = new frappe.ui.Dialog({
		title: __("Where this line comes from"),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "peek_html", options: html }],
		primary_action_label: __("Open Item"),
		primary_action: () => {
			window.open(frappe.utils.get_form_link("Item", item.item_code, true), "_blank");
		},
	});
	dialog.show();
}
