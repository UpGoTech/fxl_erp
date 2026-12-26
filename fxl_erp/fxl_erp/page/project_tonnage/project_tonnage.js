// Project Tonnage Overview — desk page `project-tonnage`.
//
// Loaded by `Page.load_assets()` from this folder, so it is eval'd on the desk as a
// classic script (no imports, no modules). One page object, one refresh, everything the
// numbers mean comes from the server method so the page cannot invent a basis:
//   fxl_erp.fxl_erp.page.project_tonnage.project_tonnage.get_overview
//
// Filters are desk-native (`page.add_field`), so they sit where every other desk page
// puts them and carry the desk's own look. The body is a KPI strip, the portfolio
// coverage bar and one table — the same shape as the tonnage mockup signed off in chat.

frappe.provide("fxl_erp.tonnage");

frappe.pages["project-tonnage"] = frappe.pages["project-tonnage"] || {};

frappe.pages["project-tonnage"].on_page_load = function (wrapper) {
	var page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Project Tonnage Overview"),
		single_column: true,
	});

	var view = new fxl_erp.tonnage.Overview(page);
	fxl_erp.tonnage.view = view;

	page.set_secondary_action(__("Project List"), function () {
		frappe.set_route("List", "Project");
	});
	page.add_inner_button(__("Refresh"), function () {
		view.refresh();
	});
	page.add_menu_item(__("Clear Filters"), function () {
		view.clear_filters();
	});
	// Same numbers as cards and charts on the desk dashboard, which cannot hold this table.
	page.add_menu_item(__("Tonnage Dashboard"), function () {
		frappe.set_route("dashboard-view", "project-tonnage");
	});
};

frappe.pages["project-tonnage"].on_page_show = function () {
	if (fxl_erp.tonnage.view) {
		fxl_erp.tonnage.view.refresh();
	}
};

fxl_erp.tonnage.num = function (value, decimals) {
	var n = flt(value, decimals === undefined ? 2 : decimals);
	return n.toLocaleString("en-IN", {
		minimumFractionDigits: decimals === undefined ? 2 : decimals,
		maximumFractionDigits: decimals === undefined ? 2 : decimals,
	});
};

// A failed fetch has to say *why*. The generic line is what leaves the next screenshot
// useless: frappe puts the server's own message in `_server_messages` (a JSON string of
// JSON strings) or, for an uncaught exception, in `exc_type`/`exception`.
fxl_erp.tonnage.error_text = function (xhr) {
	var out = "";
	try {
		var body = (xhr && xhr.responseJSON) || {};
		if (body._server_messages) {
			out = JSON.parse(body._server_messages)
				.map(function (m) {
					try {
						return JSON.parse(m).message || "";
					} catch (e) {
						return String(m);
					}
				})
				.filter(Boolean)
				.join(" ");
		}
		if (!out && body.exception) out = String(body.exception).split("\n").slice(-1)[0];
		if (!out && body.exc_type) out = body.exc_type;
	} catch (e) {
		out = "";
	}
	return out || __("Could not load the tonnage data.");
};

fxl_erp.tonnage.esc = function (text) {
	return frappe.utils.escape_html(text === null || text === undefined ? "" : String(text));
};

fxl_erp.tonnage.Overview = class Overview {
	constructor(page) {
		this.page = page;
		this.data = null;
		// Project ID first, the way the list view opens; any column can take over.
		this.sort = { field: "id", dir: "asc" };
		this.setup_filters();
		this.setup_body();
		this.refresh();
	}

	// `render()` reads numbers and escapes text through the instance, so the helpers live
	// in one place and cannot be reached for as a bare global inside a mapped row.
	num(value, decimals) {
		return fxl_erp.tonnage.num(value, decimals);
	}

	esc(text) {
		return fxl_erp.tonnage.esc(text);
	}

	setup_filters() {
		var me = this;
		var add = (df) => me.page.add_field(df);

		add({
			fieldname: "customer",
			label: __("Customer"),
			fieldtype: "Link",
			options: "Customer",
		});
		add({
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nOpen\nCompleted\nCancelled",
		});
		add({
			fieldname: "from_date",
			label: __("End Date From"),
			fieldtype: "Date",
		});
		add({
			fieldname: "to_date",
			label: __("End Date To"),
			fieldtype: "Date",
		});
		add({
			fieldname: "search",
			label: __("Search"),
			fieldtype: "Data",
		});
		add({
			fieldname: "only_lots",
			label: __("Only With Lots"),
			fieldtype: "Check",
		});

		// One delegated handler for every filter. `change` covers the Select/Date/Check
		// controls, `awesomplete-selectcomplete` the Link, and `input` lets the search box
		// filter as it is typed — binding per control is what leaves an Awesomplete-picked
		// Customer silently unfiltered.
		this.page.page_form.on("change", "input, select", () => this.refresh());
		this.page.page_form.on("awesomplete-selectcomplete", () => this.refresh());
		var timer = null;
		this.page.page_form.on("input", (e) => {
			if (e.target && e.target.closest('[data-fieldname="search"]')) {
				clearTimeout(timer);
				timer = setTimeout(() => this.refresh(), 250);
			}
		});
	}

	filters() {
		var get = (fieldname) => {
			var field = this.page.fields_dict[fieldname];
			if (!field) return null;
			var value = field.get_value ? field.get_value() : field.$input && field.$input.val();
			return value === "" || value === undefined ? null : value;
		};
		return {
			customer: get("customer"),
			status: get("status"),
			from_date: get("from_date"),
			to_date: get("to_date"),
			search: get("search"),
			only_lots: get("only_lots") ? 1 : 0,
		};
	}

	setup_body() {
		this.$body = $('<div class="pt">').appendTo(this.page.body);
		this.$body.html(
			[
				'<div class="pt-head">',
				'  <div class="pt-sub">Order tonnage vs released lots vs work orders issued — every project</div>',
				'  <div class="pt-basis" data-pt="as-of"></div>',
				"</div>",
				'<div class="pt-warn" data-pt="warn" style="display:none"></div>',
				'<div class="pt-kpis" data-pt="kpis"></div>',
				'<div class="pt-portfolio">',
				'  <div class="pt-portfolio-top">',
				'    <span data-pt="portfolio-label"></span>',
				'    <span data-pt="portfolio-abs"></span>',
				"  </div>",
				'  <div class="pt-bar"><i data-pt="portfolio-bar" style="width:0%"></i></div>',
				'  <div class="pt-legend">',
				'    <span><i class="pt-dot pt-dot-rel"></i>Released on lots</span>',
				'    <span><i class="pt-dot pt-dot-open"></i>Not yet released</span>',
				'    <span class="pt-legend-note">Work orders issued is a subset of the released tonnage — shown separately below</span>',
				"  </div>",
				"</div>",
				'<div class="pt-table-wrap">',
				"  <table>",
				"    <colgroup>",
				'      <col style="width:96px"><col><col style="width:78px"><col style="width:92px">',
				'      <col style="width:78px"><col style="width:84px"><col style="width:86px"><col style="width:92px">',
				"    </colgroup>",
				"    <thead><tr>",
				'      <th class="pt-sortable" data-sort="id">Project ID<span class="pt-caret"></span></th>',
				'      <th class="pt-sortable" data-sort="name">Project / Customer<span class="pt-caret"></span></th>',
				'      <th class="pt-num pt-sortable" data-sort="order_mt"><span>Order<span class="pt-caret"></span></span><em>MT</em></th>',
				'      <th class="pt-num pt-sortable" data-sort="so_mt"><span>Sales Order<span class="pt-caret"></span></span><em>MT</em></th>',
				'      <th class="pt-num pt-sortable" data-sort="wo_mt"><span>Work Order<span class="pt-caret"></span></span><em>MT</em></th>',
				'      <th class="pt-num pt-sortable" data-sort="balance_mt"><span>Balance<span class="pt-caret"></span></span><em>MT</em></th>',
				'      <th class="pt-sortable" data-sort="end">End Date<span class="pt-caret"></span></th>',
				'      <th class="pt-sortable" data-sort="status">Status<span class="pt-caret"></span></th>',
				"    </tr></thead>",
				'    <tbody data-pt="rows"></tbody>',
				'    <tfoot data-pt="foot"></tfoot>',
				"  </table>",
				'  <div class="pt-empty" data-pt="empty" style="display:none"></div>',
				"</div>",
				'<div class="pt-foot">',
				'  <span data-pt="basis"></span>',
				'  <span data-pt="count"></span>',
				"</div>",
			].join("\n")
		);

		// One delegated handler: the header is re-painted on every render, so binding to
		// the cells themselves would lose the listeners after the first refresh.
		this.$body.on("click", "th[data-sort]", (event) => {
			this.set_field($(event.currentTarget).attr("data-sort"));
		});
	}

	clear_filters() {
		Object.keys(this.page.fields_dict || {}).forEach((fieldname) => {
			var field = this.page.fields_dict[fieldname];
			var value = field.df && field.df.fieldtype === "Check" ? 0 : "";
			if (field.set_value) {
				field.set_value(value);
			} else if (field.$input) {
				if (field.df && field.df.fieldtype === "Check") field.$input.prop("checked", false);
				else field.$input.val("");
			}
		});
		this.refresh();
	}

	// Header click: the same field flips direction, a different field starts at its own
	// natural direction (numbers high-first, text A-Z). Sorts the rows already on screen —
	// no request, so the totals and the filters stay exactly as they were.
	set_field(field) {
		if (this.sort.field === field) {
			this.sort.dir = this.sort.dir === "asc" ? "desc" : "asc";
		} else {
			var numeric = ["order_mt", "so_mt", "wo_mt", "balance_mt"].indexOf(field) >= 0;
			this.sort = { field: field, dir: numeric ? "desc" : "asc" };
		}
		this.render();
	}

	sorted_rows(rows) {
		var field = this.sort.field;
		var dir = this.sort.dir === "asc" ? 1 : -1;
		var copy = rows.slice();
		copy.sort(function (a, b) {
			var x = a[field];
			var y = b[field];
			if (typeof x === "number" || typeof y === "number") {
				x = flt(x, 4);
				y = flt(y, 4);
			} else {
				x = String(x || "").toLowerCase();
				y = String(y || "").toLowerCase();
			}
			if (x === y) return String(a.id).localeCompare(String(b.id)) * dir;
			return (x < y ? -1 : 1) * dir;
		});
		return copy;
	}

	paint_sort() {
		var me = this;
		this.$body.find("th[data-sort]").each(function () {
			var $th = $(this);
			var active = $th.attr("data-sort") === me.sort.field;
			$th.toggleClass("pt-sorted", active).attr("aria-sort",
				active ? (me.sort.dir === "asc" ? "ascending" : "descending") : "none");
			$th.find(".pt-caret").text(active ? (me.sort.dir === "asc" ? "▲" : "▼") : "⇅");
		});
	}

	refresh() {
		if (this.loading) return;
		this.loading = true;
		var me = this;

		frappe
			.call({
				method:
					"fxl_erp.fxl_erp.page.project_tonnage.project_tonnage.get_overview",
				args: { filters: me.filters() },
				callback: function (r) {
					if (!r || !r.message) return;
					me.data = r.message;
					me.render();
				},
				always: function () {
					me.loading = false;
				},
			})
			.fail(function (xhr) {
				var message = fxl_erp.tonnage.error_text(xhr);
				console.error("[project-tonnage] fetch failed:", message, xhr);
				me.$body
					.find('[data-pt="rows"]')
					.html(
						'<tr><td colspan="8" class="pt-error">' +
							fxl_erp.tonnage.esc(message) +
							"</td></tr>"
					);
			});
	}

	render() {
		var me = this;
		var data = this.data;
		var rows = data.rows || [];
		var totals = data.totals || {};

		this.$body.find('[data-pt="as-of"]').text(
			__("As of {0}", [frappe.datetime.str_to_user(data.as_of) || data.as_of])
		);

		var warnings = data.warnings || [];
		this.$body
			.find('[data-pt="warn"]')
			.toggle(warnings.length > 0)
			.text(warnings.join(" "));

		this.$body.find('[data-pt="kpis"]').html(
			[
				me.kpi("ordered", __("Ordered"), totals.order_mt, __("across {0} projects", [totals.projects])),
				me.kpi(
					"released",
					__("Released in Lots (SO)"),
					totals.so_mt,
					__("{0} sales orders · {1} lots", [totals.so_count, totals.lots])
				),
				me.kpi(
					"issued",
					__("Work Order Issued"),
					totals.wo_mt,
					totals.wo_count
						? __("{0} work orders", [totals.wo_count])
						: __("no work orders issued yet")
				),
				me.kpi(
					"balance",
					__("Balance to Release"),
					totals.balance_mt,
					totals.order_mt
						? __("{0}% of ordered tonnage is on a lot", [me.num(totals.released_pct, 1)])
						: __("nothing ordered yet")
				),
			].join("")
		);

		var pct = flt(totals.released_pct, 2);
		this.$body
			.find('[data-pt="portfolio-label"]')
			.html(__("Portfolio coverage — <b>{0}%</b> of ordered tonnage is on a lot", [me.num(pct, 1)]));
		this.$body
			.find('[data-pt="portfolio-abs"]')
			.html("<b>" + me.num(totals.so_mt) + "</b> of <b>" + me.num(totals.order_mt) + " MT</b>");
		this.$body
			.find('[data-pt="portfolio-bar"]')
			.css("width", (pct > 0 ? Math.max(pct, 1.5) : 0) + "%");

		var ordered = this.sorted_rows(rows);
		this.paint_sort();

		this.$body.find('[data-pt="rows"]').html(
			ordered
				.map(function (r) {
					var bal = flt(r.balance_mt, 2);
					var cov = r.order_mt > 0 ? Math.min(100, (100 * r.so_mt) / r.order_mt) : 0;
					return [
						"<tr>",
						'  <td><a class="pt-pid" data-project="' + me.esc(r.id) + '">' + me.esc(r.id) + "</a></td>",
						'  <td><span class="pt-name" title="' + me.esc(r.name) + '">' + me.esc(r.name) + "</span>",
						'      <span class="pt-meta" title="' + me.esc(r.customer + (r.po ? " · PO " + r.po : "")) + '">',
						me.esc(r.customer) + (r.po ? " · PO " + me.esc(r.po) : ""),
						"</span></td>",
						'  <td class="pt-num pt-strong">' + me.num(r.order_mt) + "</td>",
						'  <td class="pt-num ' + (r.so_mt ? "pt-strong" : "pt-zero") + '">' + me.num(r.so_mt),
						r.lots && r.lots.length
							? '<div class="pt-lots">lot ' + me.esc(r.lots.join(", ")) + "</div>"
							: "",
						'      <div class="pt-coverage"><i style="width:' + cov + '%"></i></div></td>',
						'  <td class="pt-num ' + (r.wo_mt ? "pt-strong" : "pt-zero") + '">' + me.num(r.wo_mt) + "</td>",
						'  <td class="pt-num ' + (bal ? "" : "pt-zero") + '">' + me.num(bal) + "</td>",
						'  <td class="pt-date">' + (r.end ? frappe.datetime.str_to_user(r.end) : "—") + "</td>",
						'  <td><span class="pt-tag pt-tag-' + me.esc(r.status) + '">' + me.esc(r.status) + "</span></td>",
						"</tr>",
					].join("");
				})
				.join("")
		);

		this.$body.find('[data-pt="empty"]').toggle(!rows.length).text(__("No project matches these filters."));

		this.$body.find('[data-pt="foot"]').html(
			rows.length
				? [
						"<tr>",
						'  <td colspan="2" class="pt-total-label">' +
							__("Total — {0} projects", [rows.length]) +
							"</td>",
						'  <td class="pt-num">' + me.num(totals.order_mt) + "</td>",
						'  <td class="pt-num">' + me.num(totals.so_mt) + "</td>",
						'  <td class="pt-num">' + me.num(totals.wo_mt) + "</td>",
						'  <td class="pt-num">' + me.num(totals.balance_mt) + "</td>",
						'  <td colspan="2"></td>',
						"</tr>",
				  ].join("")
				: ""
		);

		this.$body
			.find('[data-pt="basis"]')
			.html(
				__(
					"MT = ordered: Project Order Qty (MT) · released: Sales Order Item total weight ÷ 1000 · issued: Work Order qty × BOM kg per unit ÷ 1000"
				)
			);
		this.$body
			.find('[data-pt="count"]')
			.text(__("{0} of {1} projects shown", [rows.length, data.considered]));

		this.$body.find(".pt-pid").on("click", function () {
			frappe.set_route("Form", "Project", $(this).attr("data-project"));
		});
	}

	kpi(kind, label, value, note) {
		return [
			'<div class="pt-kpi pt-kpi-' + kind + '">',
			'  <div class="pt-kpi-label">' + label + "</div>",
			'  <div class="pt-kpi-value">' + fxl_erp.tonnage.num(value) + "<small>MT</small></div>",
			'  <div class="pt-kpi-note">' + note + "</div>",
			"</div>",
		].join("");
	}
};
