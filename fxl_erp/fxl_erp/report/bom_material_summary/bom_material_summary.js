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
	},
};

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
}

let fxl_trace_panel = null;

function fxl_show_peek(detail) {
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

	try {
		return new (class MaterialTracePanel extends Base {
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

	const icon_button = (icon, tooltip, onclick) => {
		const glyph =
			(frappe.utils && frappe.utils.icon && frappe.utils.icon(icon, "sm")) ||
			`<span>${icon === "x" ? "✕" : "↗"}</span>`;
		return $(`<button class="fxl-peek-btn" title="${frappe.utils.escape_html(tooltip)}">`)
			.html(glyph)
			.on("click", onclick)
			.appendTo($actions);
	};

	icon_button("arrow-up-right", __("Open in full page"), () =>
		window.open(
			frappe.utils.get_form_link("Item", $panel.data("item_code") || ""),
			"_blank"
		)
	);
	icon_button("x", __("Close"), () => close());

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
	const table = item.is_free_issue
		? fxl_free_issue_table(detail)
		: fxl_parts_table(detail);
	const note = item.is_free_issue
		? __("Free issue: every piece carries the same item code, so the line is identified by the row text on its drawing.")
		: __(
				"A row that is itself a bill is exploded into its material, so the weight here is the material the drawing actually needs."
		  );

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
					<td class="fxl-trace-pos">
						${esc(part.part_number || "-")}
						${
							part.description
								? `<div class="fxl-trace-sub">${esc(part.description)}</div>`
								: ""
						}
					</td>
					<td class="num">${part.length ? format_number(part.length, null, 0) : "-"}</td>
					<td class="num">${part.width ? format_number(part.width, null, 0) : "-"}</td>
					<td class="num">${format_number(part.pieces, null, 0)}</td>
					<td class="num">${
						part.unit_weight ? format_number(part.unit_weight, null, 3) : "-"
					}</td>
					<td class="num">${format_number(part.weight_kg, null, 2)}</td>
					<td class="num">${format_number(part.paint_area, null, 2)}</td>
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
			.fxl-trace { padding: 16px 20px 28px; font-size: 12px; }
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
			.fxl-trace-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
			.fxl-trace-table.is-free-issue th:nth-child(1) { width: 22%; }
			.fxl-trace-table.is-free-issue th:nth-child(2) { width: 7%; }
			.fxl-trace-table.is-free-issue th:nth-child(3) { width: 40%; }
			.fxl-trace-table.is-free-issue th:nth-child(4) { width: 8%; }
			.fxl-trace-table.is-free-issue th:nth-child(5) { width: 8%; }
			.fxl-trace-table.is-free-issue th:nth-child(6) { width: 15%; }
			.fxl-trace-desc-cell { color: var(--text-color, #1f272e); }
			.fxl-trace-table th:nth-child(1) { width: 21%; }
			.fxl-trace-table th:nth-child(2) { width: 23%; }
			.fxl-trace-table th:nth-child(3), .fxl-trace-table th:nth-child(4) { width: 7%; }
			.fxl-trace-table th:nth-child(5) { width: 5%; }
			.fxl-trace-table th:nth-child(6), .fxl-trace-table th:nth-child(7) { width: 13%; }
			.fxl-trace-table th:nth-child(8) { width: 11%; }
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
