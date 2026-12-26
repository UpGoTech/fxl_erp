// Copyright (c) 2026, UpGo Technologies
// Filters for the BOM Material Summary, as a cascade: Project -> Sales Order ->
// BOM Creator -> BOM. The narrowest one chosen decides the scope, so picking a project
// alone summarises every BOM Creator of every sales order of that project.
//
// Clicking a row opens the peek — the right-hand drawer Frappe uses for inline previews —
// with the item and every drawing that fed its quantity, piece count, weight and paint
// area. Frappe 16 ships that drawer as frappe.ui.SidePanel (ui/side_panel.js); we use it
// when the desk has it and otherwise run an identical drawer of our own, so the trace
// always slides in and never turns into a dialog.

frappe.query_reports["BOM Material Summary"] = {
	filters: [
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "Link",
			options: "Project",
			on_change: () => fxl_clear_below("project"),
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
			on_change: () => fxl_clear_below("sales_order"),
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
			on_change: () => fxl_clear_below("bom_creator"),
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
		fxl_bind_row_peek(report);
		fxl_bind_show_button(report);
	},
};

// Frappe runs a report once when it opens and then waits: changing a filter does nothing
// until the small Refresh icon is found in the toolbar. A named button, and Enter inside
// any filter, both run it with whatever is picked.
function fxl_bind_show_button(report) {
	const run = () => report.refresh();

	report.page.set_primary_action(__("Show Report"), run, "refresh");

	report.page.wrapper.on("keypress", "input, textarea", (event) => {
		if (event.which === 13 || event.key === "Enter") {
			event.preventDefault();
			run();
		}
	});
}

// Choosing a level means the levels below it no longer belong to it: drop them so the
// report never mixes a project with a sales order of the previous one.
function fxl_clear_below(fieldname) {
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

function fxl_bind_row_peek(report) {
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
		const row = fxl_row_data(report, $(this));
		if (row) {
			fxl_open_peek(report, row);
		}
	});
}

// The datatable is rendered from report.data in order and every cell carries its
// coordinates; the item code in the first cell is the tie-breaker when they do not.
function fxl_row_data(report, $row) {
	const data = report.data || [];
	let index = $row.attr("data-row-index");

	if (index === undefined || !data[cint(index)] || !data[cint(index)].item_code) {
		const code = $row.find('.dt-cell[data-col-index="0"]').text().trim();
		index = data.findIndex((row) => row && row.item_code === code);
	}
	index = cint(index);
	return index >= 0 ? data[index] : null;
}

function fxl_open_peek(report, row) {
	frappe
		.call({
			method:
				"fxl_erp.fxl_erp.report.bom_material_summary.bom_material_summary.get_item_detail",
			args: { item_code: row.item_code, filters: report.get_values() },
		})
		.then((r) => {
			if (r.message) {
				fxl_show_peek(r.message);
			}
		});
	fxl_peek_request = { item_code: row.item_code, filters: report.get_values() };
}

let fxl_trace_panel = null;
// What the drawer is showing, so the header buttons act on it without a second fetch.
let fxl_peek_request = null;
let fxl_peek_detail = null;

function fxl_show_peek(detail) {
	fxl_peek_detail = detail;
	if (!fxl_trace_panel) {
		fxl_trace_panel = fxl_make_side_panel() || fxl_make_own_drawer();
	}
	fxl_trace_panel.open_detail(detail);
}

// Frappe 16's own drawer: it owns the slide, the resize handle, Escape and the
// back / open-in-full-page / close buttons. We subclass it and fill the body ourselves.
function fxl_make_side_panel() {
	const Base = frappe.ui && frappe.ui.SidePanel;
	if (!Base) {
		return null;
	}

	fxl_inject_trace_styles();

	try {
		return new (class MaterialTracePanel extends Base {
			// The framework's own row is back / open-in-full-page / close. A trace has
			// nothing to route to, so expand is replaced by export and print.
			make_buttons() {
				const $actions = this.$panel.find(".side-panel-actions").empty();
				fxl_action_buttons($actions, () => this.close());
			}

			open_detail(payload) {
				// One peek at a time: the framework's own drawer would otherwise sit
				// underneath ours.
				const framework_panel = frappe.ui._side_panel;
				if (framework_panel && framework_panel !== this) {
					framework_panel.close();
				}

				this.detail = payload;
				this.current = { doctype: "Item", docname: payload.item.item_code };
				this.history = [];
				this.show();
				this.render_detail();
			}

			render() {
				if (this.detail) {
					this.render_detail();
				}
			}

			render_detail() {
				const item = this.detail.item || {};

				this.$panel.find(".side-panel-back").addClass("hidden");
				this.$panel.find(".side-panel-doctype").text(__("BOM Material Summary"));
				this.$panel.find(".side-panel-title").text(item.item_code || "");

				const $indicator = this.$panel.find(".side-panel-indicator").empty();
				if (frappe.ui.badge) {
					frappe.ui
						.badge({ label: item.item_group || __("Item"), theme: "gray" })
						.appendTo($indicator);
				}

				this.$body.find(".side-panel-skeleton, .side-panel-message").remove();
				this.$body.find(".side-panel-doc").addClass("hidden");

				let $wrap = this.$body.find(".fxl-trace");
				if (!$wrap.length) {
					$wrap = $('<div class="fxl-trace"></div>').appendTo(this.$body);
				}
				$wrap.html(fxl_trace_html(this.detail)).removeClass("hidden");
			}
		})();
	} catch (e) {
		console.warn("fxl: the desk side panel could not be created", e);
		return null;
	}
}

// Same drawer, drawn by us: fixed right, slide on `right`, drag handle, Escape. Used
// when the desk has no frappe.ui.SidePanel, so a row click is never a dialog.
function fxl_make_own_drawer() {
	fxl_inject_trace_styles();

	const $panel = $(`
		<div class="fxl-peek hidden">
			<div class="fxl-peek-resizer" title="${__("Drag to resize")}"></div>
			<div class="fxl-peek-header">
				<div class="fxl-peek-heading">
					<span class="fxl-peek-doctype"></span>
					<span class="fxl-peek-sep">/</span>
					<span class="fxl-peek-title"></span>
					<span class="fxl-peek-indicator"></span>
				</div>
				<div class="fxl-peek-actions"></div>
			</div>
			<div class="fxl-peek-body"></div>
		</div>
	`).appendTo(document.body);

	const $body = $panel.find(".fxl-peek-body");
	const $actions = $panel.find(".fxl-peek-actions");

	fxl_action_buttons($actions, () => close());

	const close = () => {
		$panel.removeClass("is-open");
		$("body").removeClass("fxl-peek-open");
		setTimeout(() => {
			if (!$panel.hasClass("is-open")) {
				$panel.addClass("hidden");
			}
		}, 240);
	};

	$(document).on("keydown.fxlpeek", (e) => {
		if (e.key === "Escape" && $panel.hasClass("is-open") && !$(".modal:visible").length) {
			close();
		}
	});
	if (frappe.router && frappe.router.on) {
		frappe.router.on("change", close);
	}

	// Drag the left edge; the width is remembered like the framework remembers its own.
	const stored = parseInt(localStorage.getItem("fxl_peek_width"), 10);
	if (stored) {
		$panel[0].style.setProperty("--fxl-peek-width", `${stored}px`);
	}
	$panel.find(".fxl-peek-resizer").on("mousedown", (e) => {
		e.preventDefault();
		const start_x = e.clientX;
		const start_width = $panel.outerWidth();
		$("body").addClass("fxl-peek-resizing");

		const move = (ev) =>
			$panel[0].style.setProperty(
				"--fxl-peek-width",
				`${Math.max(380, Math.min(window.innerWidth - 120, start_width + (start_x - ev.clientX)))}px`
			);
		const up = () => {
			$(document).off("mousemove.fxlpeek mouseup.fxlpeek");
			$("body").removeClass("fxl-peek-resizing");
			localStorage.setItem("fxl_peek_width", $panel.outerWidth());
		};
		$(document).on("mousemove.fxlpeek", move).on("mouseup.fxlpeek", up);
	});

	return {
		open_detail(detail) {
			const item = detail.item || {};
			const framework_panel = frappe.ui._side_panel;
			if (framework_panel && framework_panel.close) {
				framework_panel.close();
			}

			$panel.data("item_code", item.item_code || "");
			$panel.find(".fxl-peek-doctype").text(__("BOM Material Summary"));
			$panel.find(".fxl-peek-title").text(item.item_code || "");
			$panel.find(".fxl-peek-indicator").html(
				`<span class="fxl-peek-badge">${frappe.utils.escape_html(
					item.item_group || __("Item")
				)}</span>`
			);
			$body.html(`<div class="fxl-trace">${fxl_trace_html(detail)}</div>`);

			$panel.removeClass("hidden");
			void $panel[0].offsetWidth; // commit the closed position before sliding
			$panel.addClass("is-open");
			$("body").addClass("fxl-peek-open");
		},
		close,
	};
}

function fxl_trace_html(detail) {
	fxl_inject_trace_styles();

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
				`<div class="fxl-trace-fact"><span>${label}</span><b>${frappe.utils.escape_html(
					String(value)
				)}</b></div>`
		)
		.join("");

	const kpis = [
		[__("Pieces"), format_number(totals.pieces, null, 0)],
		[__("Weight"), `${format_number(totals.weight_kg, null, 2)} kg`],
		// Plate is taken off the sheet by the square metre, section off the length by the
		// metre — the same split the summary column carries.
		totals.area_m2 && [
			item.measure_kind === "Mesh" ? __("Mesh Area") : __("Plate Area"),
			`${format_number(totals.area_m2, null, 3)} m²`,
		],
		totals.length_m && [__("Section Length"), `${format_number(totals.length_m, null, 2)} m`],
		// Nothing to paint on rubber and fasteners; a 0.00 m² tile only invites doubt.
		item.area_per_unit && [
			__("Paint Area"),
			`${format_number(totals.paint_area, null, 2)} m²`,
		],
		[__("Drawings"), format_number(totals.drawings, null, 0)],
	]
		.filter(Boolean)
		.map(
			([label, value]) =>
				`<div class="fxl-trace-kpi"><span>${label}</span><b>${value}</b></div>`
		)
		.join("");

	// Two layouts: the free-issue code stands for a hundred unrelated pieces, so there the
	// row text is the point and the plate columns are noise.
	const table = item.is_catch_all
		? fxl_free_issue_table(detail)
		: fxl_parts_table(detail);
	let note = __(
		"A row that is itself a bill is exploded into its material, so the weight here is the material the drawing actually needs."
	);
	if (item.is_free_issue) {
		note = __(
			"Free issue: every piece carries the same item code, so the line is identified by the row text on its drawing."
		);
	} else if (item.is_catch_all) {
		note = item.item_code === "BOI"
			? __(
					"Bought out: items the customer does not supply free share one code, so the line is identified by the row text on its drawing."
			  )
			: __(
					"Machined items: bought-out hubs, bushes and turned parts share one code, so the line is identified by the row text on its drawing."
			  );
	}

	return `
		<div class="fxl-trace-head">
			<div class="fxl-trace-name">${frappe.utils.escape_html(item.item_name || "")}</div>
			<div class="fxl-trace-desc">${frappe.utils
				.escape_html(item.description || "")
				.replace(/\n/g, "<br>")}</div>
		</div>
		<div class="fxl-trace-facts">${facts}</div>
		<div class="fxl-trace-kpis">${kpis}</div>
		${table}
		<div class="fxl-trace-note">${note}</div>
	`;
}

// ---------------------------------------------------------------------------------
// header actions: export and print
// ---------------------------------------------------------------------------------

// Icon-only buttons, drawn with inline SVG: an icon name from the desk sprite varies
// between versions and a missing symbol leaves an empty button.
const FXL_ICONS = {
	download: `<path d="M12 3v12"/><path d="m7.5 10.5 4.5 4.5 4.5-4.5"/><path d="M4.5 20.5h15"/>`,
	printer: `<path d="M6.5 9V3.5h11V9"/><path d="M6.5 17.5h-2a1 1 0 0 1-1-1v-5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2v5a1 1 0 0 1-1 1h-2"/><rect x="6.5" y="14" width="11" height="6.5" rx="1"/>`,
	x: `<path d="M18 6 6 18"/><path d="m6 6 12 12"/>`,
};

function fxl_action_buttons($actions, on_close) {
	const add = (name, tooltip, onclick) => {
		const svg = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
			stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"
			width="16" height="16">${FXL_ICONS[name]}</svg>`;
		return $(
			`<button type="button" class="fxl-peek-btn" title="${frappe.utils.escape_html(
				tooltip
			)}" aria-label="${frappe.utils.escape_html(tooltip)}"></button>`
		)
			.html(svg)
			.on("click", onclick)
			.appendTo($actions);
	};

	add("download", __("Export to Excel"), () => fxl_export_excel());
	add("printer", __("Print"), () => fxl_print_trace(fxl_peek_detail));
	add("x", __("Close"), on_close);
}

// The workbook is built server-side from the same get_item_detail() the drawer uses, so
// the sheet cannot disagree with what is on screen.
function fxl_export_excel() {
	if (!fxl_peek_request) {
		return;
	}
	const query = $.param({
		item_code: fxl_peek_request.item_code,
		filters: JSON.stringify(fxl_peek_request.filters || {}),
	});
	const url = frappe.urllib.get_full_url(
		"/api/method/fxl_erp.fxl_erp.report.bom_material_summary.bom_material_summary.export_item_detail?" +
			query
	);
	const link = document.createElement("a");
	link.href = url;
	link.download = "";
	document.body.appendChild(link);
	link.click();
	link.remove();
}

// Printed through a hidden frame, so the drawer and the report stay where they are.
function fxl_print_trace(detail) {
	if (!detail) {
		return;
	}

	const frame = document.createElement("iframe");
	frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;";
	document.body.appendChild(frame);

	const doc = frame.contentWindow.document;
	doc.open();
	doc.write(fxl_print_html(detail));
	doc.close();

	frame.contentWindow.focus();
	setTimeout(() => {
		frame.contentWindow.print();
		// Keep the frame alive while the dialog is open, then drop it.
		setTimeout(() => frame.remove(), 60000);
	}, 150);
}

function fxl_print_html(detail) {
	const item = detail.item || {};
	const totals = detail.totals || {};
	const parts = detail.parts || [];
	const esc = frappe.utils.escape_html;
	const free_issue = item.is_catch_all;

	const head = free_issue
		? [__("Drawing"), __("Pos"), __("Description"), __("L (mm)"), __("Qty"), __("Total Wt (kg)")]
		: [
				__("Drawing"),
				__("Pos"),
				__("L (mm)"),
				__("W (mm)"),
				__("Qty"),
				__("Unit Wt (kg)"),
				__("Total Wt (kg)"),
				__("Paint Area (m²)"),
				__("Area / Length"),
		  ];

	const cells = (part) =>
		free_issue
			? [
					esc(part.drawing || ""),
					esc(part.part_number || "-"),
					esc(part.description || "-"),
					part.length ? format_number(part.length, null, 0) : "-",
					format_number(part.pieces, null, 0),
					format_number(part.weight_kg, null, 2),
			  ]
			: [
					esc(part.drawing || ""),
					esc(part.part_number || "-"),
					part.length ? format_number(part.length, null, 0) : "-",
					part.width ? format_number(part.width, null, 0) : "-",
					format_number(part.pieces, null, 0),
					part.unit_weight ? format_number(part.unit_weight, null, 3) : "-",
					format_number(part.weight_kg, null, 2),
					format_number(part.paint_area, null, 2),
					esc(part.measure || "-"),
			  ];

	const number_from = free_issue ? 3 : 2; // first right-aligned column
	const body = parts
		.map((part) => {
			const row = cells(part)
				.map(
					(cell, index) =>
						`<td class="${index >= number_from ? "num" : ""}">${cell}</td>`
				)
				.join("");
			return `<tr>${row}</tr>`;
		})
		.join("");

	const total_cells = free_issue
		? `<td colspan="4">${__("Total")}</td><td class="num">${format_number(
				totals.pieces,
				null,
				0
		  )}</td><td class="num">${format_number(totals.weight_kg, null, 2)}</td>`
		: `<td colspan="4">${__("Total")}</td><td class="num">${format_number(
				totals.pieces,
				null,
				0
		  )}</td><td class="num"></td><td class="num">${format_number(
				totals.weight_kg,
				null,
				2
		  )}</td><td class="num">${format_number(totals.paint_area, null, 2)}</td><td class="num">${
			totals.area_m2
				? `${format_number(totals.area_m2, null, 3)} m²`
				: totals.length_m
				? `${format_number(totals.length_m, null, 2)} m`
				: ""
		}</td>`;

	const facts = [
		[__("Item Group"), item.item_group],
		[__("Stock UOM"), item.stock_uom],
		[__("Pieces"), format_number(totals.pieces, null, 0)],
		[__("Weight"), `${format_number(totals.weight_kg, null, 2)} kg`],
		[__("Paint Area"), item.area_per_unit ? `${format_number(totals.paint_area, null, 2)} m²` : "-"],
		[
			__("Area / Length"),
			totals.area_m2
				? `${format_number(totals.area_m2, null, 3)} m²`
				: totals.length_m
				? `${format_number(totals.length_m, null, 2)} m`
				: "-",
		],
		[__("Drawings"), format_number(totals.drawings, null, 0)],
	]
		.filter(([, value]) => value !== undefined && value !== null && value !== "")
		.map(([label, value]) => `<div><span>${label}</span><b>${esc(String(value))}</b></div>`)
		.join("");

	// Fixed column widths, because the page box is fixed too: a wrapped header must not
	// re-flow the numbers underneath it.
	const widths = free_issue ? [24, 8, 38, 8, 8, 14] : [21, 6, 7, 7, 6, 13, 13, 13, 14];
	const cols = widths.map((width) => `<col style="width:${width}%">`).join("");

	// A4 portrait, always: the page box is declared, the header repeats on every page and
	// no row is split across a page break.
	return `<!DOCTYPE html><html><head><meta charset="utf-8">
		<title>${esc(item.item_code || "")}</title>
		<style>
			@page { size: A4 portrait; margin: 12mm 10mm; }
			html, body { width: 190mm; }
			body {
				font-family: Inter, -apple-system, "Segoe UI", sans-serif; color: #1f272e;
				font-size: 8.5pt; margin: 0;
			}
			h1 { font-size: 12pt; margin: 0 0 1.5mm; }
			h2 { font-size: 8.5pt; margin: 0 0 1mm; font-weight: 500; color: #6c7680; }
			.facts { display: flex; flex-wrap: wrap; gap: 1.5mm 7mm; margin: 3mm 0 4mm; font-size: 8pt; }
			.facts span { color: #6c7680; margin-right: 1.5mm; }
			table { width: 100%; border-collapse: collapse; table-layout: fixed; }
			thead { display: table-header-group; }
			tfoot { display: table-row-group; }
			tr { page-break-inside: avoid; }
			th, td {
				padding: 1.3mm 1.5mm; border-bottom: 0.2mm solid #e2e6e9;
				text-align: left; word-wrap: break-word;
			}
			th { font-weight: 500; color: #6c7680; font-size: 7.5pt; }
			.num { text-align: right; font-variant-numeric: tabular-nums; }
			tfoot td { font-weight: 600; border-top: 0.4mm solid #b9c1c7; border-bottom: none; }
			.note { margin-top: 3mm; color: #6c7680; font-size: 7.5pt; }
			@media print { body { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
		</style></head><body>
		<h1>${esc(item.item_code || "")} — ${esc(item.item_name || "")}</h1>
		<h2>${__("BOM Material Summary")} · ${__("where this line comes from")} · ${esc(
		frappe.datetime.now_datetime()
	)}</h2>
		<div class="facts">${facts}</div>
		<table>
			<colgroup>${cols}</colgroup>
			<thead><tr>${head.map((label) => `<th>${label}</th>`).join("")}</tr></thead>
			<tbody>${body}</tbody>
			<tfoot><tr>${total_cells}</tr></tfoot>
		</table>
		<div class="note">${__("Each drawing is counted at the quantity its order asks for.")}</div>
		</body></html>`;
}

// Plates, sections and the rest: dimensions, unit weight and paint matter.
function fxl_parts_table(detail) {
	const totals = detail.totals || {};
	const esc = frappe.utils.escape_html;

	// No `html` argument to get_form_link: with it the function returns a whole <a> tag,
	// and a plain href (no data-doctype) keeps the panel from previewing the drawing
	// over this trace.
	const rows = (detail.parts || [])
		.map((part) => {
			const link = frappe.utils.get_form_link("BOM Creator", part.drawing_ref || "");
			return `
				<tr>
					<td><a href="${link}" target="_blank">${esc(part.drawing || "")}</a></td>
					<td class="fxl-trace-pos">${esc(part.part_number || "-")}</td>
					<td class="num">${part.length ? format_number(part.length, null, 0) : "-"}</td>
					<td class="num">${part.width ? format_number(part.width, null, 0) : "-"}</td>
					<td class="num">${format_number(part.pieces, null, 0)}</td>
					<td class="num">${
						part.unit_weight ? format_number(part.unit_weight, null, 3) : "-"
					}</td>
					<td class="num">${format_number(part.weight_kg, null, 2)}</td>
					<td class="num">${format_number(part.paint_area, null, 2)}</td>
					<td class="num">${frappe.utils.escape_html(part.measure || "-")}</td>
				</tr>`;
		})
		.join("");

	return `
		<table class="fxl-trace-table">
			<thead>
				<tr>
					<th>${__("Drawing")}</th>
					<th>${__("Pos")}</th>
					<th class="num" title="${__("Length (mm)")}">${__("L (mm)")}</th>
					<th class="num" title="${__("Width (mm)")}">${__("W (mm)")}</th>
					<th class="num">${__("Qty")}</th>
					<th class="num" title="${__("Unit Weight (kg)")}">${__("Unit Wt (kg)")}</th>
					<th class="num" title="${__("Total Weight (kg)")}">${__("Total Wt (kg)")}</th>
					<th class="num">${__("Paint Area (m²)")}</th>
					<th class="num" title="${__("Area for plate, length for section")}">${__(
						"Area / Length"
					)}</th>
				</tr>
			</thead>
			<tbody>${rows}</tbody>
			<tfoot>
				<tr>
					<td colspan="4">${__("Total")} — ${__(
						"each drawing at the quantity its order asks for"
					)}</td>
					<td class="num">${format_number(totals.pieces, null, 0)}</td>
					<td class="num"></td>
					<td class="num">${format_number(totals.weight_kg, null, 2)}</td>
					<td class="num">${format_number(totals.paint_area, null, 2)}</td>
					<td class="num">${frappe.utils.escape_html(
						totals.area_m2
							? `${format_number(totals.area_m2, null, 3)} m²`
							: totals.length_m
							? `${format_number(totals.length_m, null, 2)} m`
							: ""
					)}</td>
				</tr>
			</tfoot>
		</table>`;
}

// Free issue: one item code for rubber, fasteners and bought-outs, so the row text is
// what identifies the piece and the plate columns would all read "-".
function fxl_free_issue_table(detail) {
	const totals = detail.totals || {};
	const esc = frappe.utils.escape_html;

	const rows = (detail.parts || [])
		.map((part) => {
			const link = frappe.utils.get_form_link("BOM Creator", part.drawing_ref || "");
			return `
				<tr>
					<td><a href="${link}" target="_blank">${esc(part.drawing || "")}</a></td>
					<td class="fxl-trace-pos">${esc(part.part_number || "-")}</td>
					<td class="fxl-trace-desc-cell">${esc(part.description || "-")}</td>
					<td class="num">${part.length ? format_number(part.length, null, 0) : "-"}</td>
					<td class="num">${format_number(part.pieces, null, 0)}</td>
					<td class="num">${format_number(part.weight_kg, null, 2)}</td>
				</tr>`;
		})
		.join("");

	return `
		<table class="fxl-trace-table is-free-issue">
			<thead>
				<tr>
					<th>${__("Drawing")}</th>
					<th>${__("Pos")}</th>
					<th>${__("Description")}</th>
					<th class="num" title="${__("Length (mm)")}">${__("L (mm)")}</th>
					<th class="num">${__("Qty")}</th>
					<th class="num" title="${__("Total Weight (kg)")}">${__("Total Wt (kg)")}</th>
				</tr>
			</thead>
			<tbody>${rows}</tbody>
			<tfoot>
				<tr>
					<td colspan="4">${__("Total")} — ${__(
						"each drawing at the quantity its order asks for"
					)}</td>
					<td class="num">${format_number(totals.pieces, null, 0)}</td>
					<td class="num">${format_number(totals.weight_kg, null, 2)}</td>
				</tr>
			</tfoot>
		</table>`;
}

function fxl_inject_trace_styles() {
	if (document.getElementById("fxl-trace-styles")) {
		return;
	}
	$("head").append(`
		<style id="fxl-trace-styles">
			.fxl-trace {
				padding: 16px 20px 28px;
				font-size: 12px;
				/* Nine numeric columns do not fit a narrow drawer: scroll rather than clip. */
				overflow-x: auto;
			}
			.fxl-trace-head { margin-bottom: 14px; }
			.fxl-trace-name { font-weight: 600; font-size: 14px; color: var(--text-color, #1f272e); }
			.fxl-trace-desc { color: var(--text-muted, #6c7680); margin-top: 4px; line-height: 1.5; }
			.fxl-trace-facts { display: flex; flex-wrap: wrap; gap: 6px 24px; margin-bottom: 14px; }
			.fxl-trace-fact span { color: var(--text-muted, #6c7680); margin-right: 6px; }
			.fxl-trace-kpis { display: flex; gap: 10px; margin-bottom: 16px; }
			.fxl-trace-kpi {
				flex: 1; padding: 8px 10px; border-radius: 6px;
				background: var(--bg-light-gray, #f4f5f6);
				border: 1px solid var(--border-color, #e2e6e9);
			}
			.fxl-trace-kpi span { display: block; color: var(--text-muted, #6c7680); font-size: 11px; }
			.fxl-trace-kpi b { font-size: 13px; color: var(--text-color, #1f272e); }
			/* Nine columns need room: below this the drawer scrolls sideways instead of
			   squeezing the drawing links into four lines. */
			.fxl-trace-table { width: 100%; min-width: 560px; border-collapse: collapse; table-layout: fixed; }
			.fxl-trace-table.is-free-issue th:nth-child(1) { width: 22%; }
			.fxl-trace-table.is-free-issue th:nth-child(2) { width: 7%; }
			.fxl-trace-table.is-free-issue th:nth-child(3) { width: 40%; }
			.fxl-trace-table.is-free-issue th:nth-child(4) { width: 8%; }
			.fxl-trace-table.is-free-issue th:nth-child(5) { width: 8%; }
			.fxl-trace-table.is-free-issue th:nth-child(6) { width: 15%; }
			.fxl-trace-desc-cell { color: var(--text-color, #1f272e); }
			.fxl-trace-table th:nth-child(1) { width: 20%; }
			.fxl-trace-table th:nth-child(2) { width: 7%; }
			.fxl-trace-table th:nth-child(3), .fxl-trace-table th:nth-child(4) { width: 7%; }
			.fxl-trace-table th:nth-child(5) { width: 6%; }
			.fxl-trace-table th:nth-child(6), .fxl-trace-table th:nth-child(7) { width: 12%; }
			.fxl-trace-table th:nth-child(8) { width: 13%; }
			.fxl-trace-table th:nth-child(9) { width: 16%; }
			.fxl-trace-table th, .fxl-trace-table td {
				box-sizing: border-box; padding: 7px 8px; vertical-align: top;
				border-bottom: 1px solid var(--border-color, #eef1f3);
			}
			.fxl-trace-table th {
				text-align: left; font-weight: 500; color: var(--text-muted, #6c7680);
				border-bottom-color: var(--border-color, #e2e6e9);
			}
			.fxl-trace-table td { color: var(--text-color, #1f272e); }
			.fxl-trace-table .num { text-align: right; font-variant-numeric: tabular-nums; }
			.fxl-trace-table td:nth-child(-n + 2) { word-break: break-word; }
			.fxl-trace-table tfoot td {
				font-weight: 600; border-top: 1px solid var(--border-color, #e2e6e9);
				border-bottom: none;
			}
			.fxl-trace-sub, .fxl-trace-pos { color: var(--text-muted, #6c7680); }
			.fxl-trace-table .fxl-trace-sub { font-size: 11px; line-height: 1.4; margin-top: 1px; }
			.fxl-trace-note { margin-top: 12px; color: var(--text-muted, #6c7680); font-size: 11px; }

			/* The fallback drawer — same geometry as Frappe's side panel. */
			.fxl-peek {
				--fxl-peek-width: clamp(380px, 46vw, 780px);
				position: fixed; top: 0; bottom: 0; right: calc(-1 * var(--fxl-peek-width));
				width: var(--fxl-peek-width); z-index: 1010; display: flex; flex-direction: column;
				background: var(--surface-base, #fff); border-left: 1px solid var(--border-color, #e2e6e9);
				box-shadow: -8px 0 24px rgba(0, 0, 0, .08);
				transition: right 200ms ease;
			}
			.fxl-peek.hidden { display: none; }
			.fxl-peek.is-open { right: 0; }
			body.fxl-peek-resizing .fxl-peek { transition: none; }
			body.fxl-peek-resizing { user-select: none; }
			.fxl-peek-resizer {
				position: absolute; top: 0; bottom: 0; left: -4px; width: 8px;
				cursor: col-resize; z-index: 1;
			}
			.fxl-peek-header {
				display: flex; align-items: center; justify-content: space-between;
				min-height: 56px; padding: 0 8px 0 16px; flex: none;
				border-bottom: 1px solid var(--border-color, #e2e6e9);
			}
			.fxl-peek-heading { display: flex; align-items: center; gap: 6px; font-size: 13px; min-width: 0; }
			.fxl-peek-doctype, .fxl-peek-sep { color: var(--text-muted, #6c7680); }
			.fxl-peek-title {
				font-weight: 600; color: var(--text-color, #1f272e);
				overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
			}
			.fxl-peek-badge {
				background: var(--bg-light-gray, #f4f5f6); color: var(--text-muted, #6c7680);
				border-radius: 6px; padding: 2px 8px; font-size: 11px;
			}
			.fxl-peek-actions { display: flex; align-items: center; gap: 4px; }
			.fxl-peek-btn {
				width: 28px; height: 28px; display: grid; place-items: center;
				border: none; background: transparent; border-radius: 6px; color: var(--text-muted, #6c7680);
			}
			.fxl-peek-btn:hover { background: var(--bg-light-gray, #f4f5f6); }
			.fxl-peek-body { flex: 1; overflow-y: auto; }
		</style>
	`);
}
