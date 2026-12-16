// Client-side mirror of fxl_erp/overrides/project.py — keeps the derived amounts
// live while the user types. The server-side validate() stays authoritative, so a
// value edited through the API or an import is still recalculated.
frappe.ui.form.on("Project", {
	fxl_order_qty: fxl_calculate_order_amounts,
	fxl_order_uom: fxl_calculate_order_amounts,
	fxl_rate_per_kg: fxl_calculate_order_amounts,
	fxl_gst_rate: fxl_calculate_order_amounts,
	fxl_payment_milestones_add: fxl_calculate_order_amounts,
	fxl_payment_milestones_remove: fxl_calculate_order_amounts,
	refresh(frm) {
		fxl_calculate_order_amounts(frm);
	},
});

function fxl_calculate_order_amounts(frm) {
	// Rate is quoted per KG, so MT quantities are converted first — same rule as
	// quantity_in_kg() on the server.
	const qty = flt(frm.doc.fxl_order_qty || 0);
	const kg = frm.doc.fxl_order_uom === "MT" ? qty * 1000 : qty;
	const value = flt((kg * flt(frm.doc.fxl_rate_per_kg || 0)).toFixed(2));

	const gst = flt(((value * flt(frm.doc.fxl_gst_rate || 0)) / 100).toFixed(2));

	// Same MT normalisation as the server: the list view column reads this field.
	frm.set_value("fxl_order_qty_mt", flt((kg / 1000).toFixed(2)));
	frm.set_value("fxl_order_value", value);
	frm.set_value("fxl_gst_amount", gst);
	frm.set_value("fxl_total_order_value", flt((value + gst).toFixed(2)));

	(frm.doc.fxl_payment_milestones || []).forEach((row) => {
		frappe.model.set_value(
			row.doctype,
			row.name,
			"amount",
			flt(((value * flt(row.percentage || 0)) / 100).toFixed(2))
		);
	});
}
