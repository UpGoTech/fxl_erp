# Copyright (c) 2026, UpGo Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class FXLERPSettings(Document):
	"""Controller for the FXL ERP Settings single.

	The class name is not a style choice: frappe.model.document.import_controller
	resolves it as `doctype.replace(" ", "").replace("-", "")`. "FXL ERP Settings"
	must therefore be exactly `FXLERPSettings` - title-casing it (FXLErpSettings)
	makes getattr() miss and raises `ImportError: FXL ERP Settings`.
	"""

	pass
