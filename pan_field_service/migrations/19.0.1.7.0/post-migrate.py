# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Odoo installs the module between Field Service and Helpdesk by itself
    when one of the two comes in. Where both are there already, this does."""
    Module = api.Environment(cr, SUPERUSER_ID, {})["ir.module.module"]
    there = [
        ("name", "=", "helpdesk_mgmt"),
        ("state", "in", ("installed", "to upgrade")),
    ]
    bridge = [
        ("name", "=", "pan_field_service_helpdesk"),
        ("state", "=", "uninstalled"),
    ]
    if Module.search_count(there):
        Module.search(bridge).button_install()
