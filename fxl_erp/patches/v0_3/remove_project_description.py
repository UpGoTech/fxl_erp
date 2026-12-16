"""Retire the Project Description custom field.

FXL asked for it out of the Details tab. It was a custom field (fxl_project_description),
so it cannot simply be dropped from fixtures — fixtures import, they never prune. Deleting
it here also drops the column, which is why this is a patch and not a fixture edit.

Re-adding it later means a new Custom Field record and a new commit; the values are gone
with the column.
"""

from frappe.custom.doctype.custom_field.custom_field import delete_custom_fields


def execute():
	delete_custom_fields({"Project": ["fxl_project_description"]})
