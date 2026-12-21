// Copyright (c) 2026, UpGo Technologies
// Filters for the BOM Material Summary, as a cascade: Project -> Sales Order ->
// BOM Creator -> BOM. The narrowest one chosen decides the scope, so picking a project
// alone summarises every BOM Creator of every sales order of that project.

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
