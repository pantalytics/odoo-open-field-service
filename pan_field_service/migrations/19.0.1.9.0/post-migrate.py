# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """My work today was a server action, and Odoo asks whether to run one that is the
    first screen of a user."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    for name in ("action_my_work_today", "action_my_work"):
        old = env.ref(f"pan_field_service.{name}", raise_if_not_found=False)
        new = env.ref(f"pan_field_service.{name}_window")
        if old:
            users = env["res.users"].search([("action_id", "=", old.id)])
            users.action_id = new.id
