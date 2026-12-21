// Copyright (c) 2026, UpGo Technologies
// Filters for the BOM Material Summary: one document, weight by item, painted area and
// the free-issue list. Opening the report with nothing chosen loads the newest default
// BOM, which is what a shop-floor user means nine times out of ten.

frappe.query_reports["BOM Material Summary"] = {
	filters: [
		{
			fieldname: "bom",
			label: __("BOM"),
			fieldtype: "Link",
			options: "BOM",
			get_query: () => ({ filters: { docstatus: 1 } }),
		},
		{
			fieldname: "bom_creator",
			label: __("BOM Creator"),
			fieldtype: "Link",
			options: "BOM Creator",
		},
		{
			fieldname: "free_issue_only",
			label: __("Free issue only"),
			fieldtype: "Check",
		},
	],

	onload: function (report) {
		const bom = report.get_filter_value("bom");
		const creator = report.get_filter_value("bom_creator");

		if (!bom && !creator) {
			frappe.db
				.get_list("BOM", {
					filters: { docstatus: 1, is_default: 1 },
					order_by: "modified desc",
					limit: 1,
					fields: ["name"],
				})
				.then((rows) => {
					if (rows.length) {
						report.set_filter_value("bom", rows[0].name);
						report.refresh();
					}
				});
		}
	},
};
