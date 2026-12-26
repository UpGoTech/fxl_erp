// Project list view.
//
// Two things:
//
// 1. Order Qty (MT) is stored as a Float with precision 2, but Frappe's Float formatter
//    drops the decimals of whole numbers (650 -> "650") unless the caller asks for them.
//    The formatter below keeps the column at a fixed two decimals (650.00) without
//    changing the stored value: sorting, filtering and exports still use the number.
//
// 2. A "Tonnage Overview" button opening the `project-tonnage` desk page. The list is
//    where a project gets looked up, so the overview belongs one click away from it.
//    The previous `onload`, if another app set one, is captured *outside* the
//    Object.assign below: reading it from the settings object inside the handler would
//    read this very function back and recurse.

(function () {
	var settings = frappe.listview_settings["Project"] || {};
	var previous_onload = settings.onload;

	function tonnage_onload(listview) {
		if (previous_onload && previous_onload !== tonnage_onload) {
			previous_onload(listview);
		}
		if (listview.page && listview.page.add_inner_button) {
			listview.page.add_inner_button(__("Tonnage Overview"), function () {
				frappe.set_route("project-tonnage");
			});
		}
	}

	frappe.listview_settings["Project"] = Object.assign(settings, {
		onload: tonnage_onload,
		formatters: Object.assign({}, settings.formatters || {}, {
			fxl_order_qty_mt: function (value) {
				if (value === null || value === undefined || value === "") {
					return "";
				}
				return frappe.format(
					flt(value),
					{ fieldtype: "Float", precision: 2 },
					{ always_show_decimals: true }
				);
			},
		}),
	});
})();
