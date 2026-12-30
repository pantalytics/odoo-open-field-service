# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """The timesheet project is the company's own: uninstalling must not take
    it and its hours along, which an xml id of this module would."""
    cr.execute(
        "UPDATE ir_model_data SET module = '__pan_field_service__' "
        "WHERE module = 'pan_field_service' "
        "AND name LIKE 'timesheet\\_project\\_company\\_%'"
    )
