# Copyright (c) 2026, UpGo Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase


class TestFXLErpSettings(FrappeTestCase):
	def test_single_loads(self):
		"""The settings single must be readable with defaults applied."""
		settings = frappe.get_single("FXL ERP Settings")
		self.assertIn(settings.enabled, (0, 1))
