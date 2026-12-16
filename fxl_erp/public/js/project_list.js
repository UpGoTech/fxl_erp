// Project list view.
//
// Order Qty (MT) is stored as a Float with precision 2, but Frappe's Float formatter
// drops the decimals of whole numbers (650 -> "650") unless the caller asks for them.
// This keeps the column at a fixed two decimals (650.00) without changing the stored
// value: sorting, filtering and exports still use the plain number.
frappe.listview_settings["Project"] = Object.assign(
	frappe.listview_settings["Project"] || {},
	{
		formatters: Object.assign(
			(frappe.listview_settings["Project"] || {}).formatters || {},
			{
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
			}
		),
	}
);
