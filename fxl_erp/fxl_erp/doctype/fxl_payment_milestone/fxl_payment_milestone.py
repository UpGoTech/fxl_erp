# Copyright (c) 2026, UpGo Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class FXLPaymentMilestone(Document):
	"""Row of a Project's payment schedule.

	`amount` is derived from the parent's order value and this row's percentage;
	the computation lives in fxl_erp.overrides.project so it is one place, not two.
	"""

	pass
