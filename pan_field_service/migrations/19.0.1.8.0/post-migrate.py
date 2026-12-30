# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """My Work was an app of its own. What is in it is under Field Service now, also
    a menu somebody added: Odoo would put that on the home screen."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    old = env["ir.ui.menu"]
    for name in ("menu_my_work_root", "menu_my_work_today"):
        old |= env.ref(f"pan_field_service.{name}", raise_if_not_found=False) or old
    left = env["ir.ui.menu"].search(
        [("parent_id", "in", old.ids), ("id", "not in", old.ids)]
    )
    left.parent_id = env.ref("fieldservice.operations")
    who = env.ref("pan_field_service.group_technician")
    who |= env.ref("fieldservice.group_fsm_user_own")
    left.filtered(lambda menu: not menu.group_ids).group_ids = who
    old.unlink()
