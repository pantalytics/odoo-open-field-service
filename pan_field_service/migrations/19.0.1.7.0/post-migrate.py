# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api
from odoo.addons.pan_field_service import own_texts


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # There is Dutch now. It comes in after this, where there is none.
    own_texts.keep(env)
    _install_the_bridge(env)


def _install_the_bridge(env):
    """Odoo installs the module between Field Service and Helpdesk by itself
    when one of the two comes in. Where both are there already, this does."""
    Module = env["ir.module.module"]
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
