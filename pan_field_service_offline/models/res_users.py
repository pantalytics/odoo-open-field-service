# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.tools import hmac


class ResUsers(models.Model):
    _inherit = "res.users"

    def _pan_offline_user(self):
        """Whether the page is for them: who works on orders."""
        return self.has_group("pan_field_service.group_technician") or self.has_group(
            "fieldservice.group_fsm_user_own"
        )

    def _pan_offline_owner(self):
        """Whose the data on a phone is. Says nothing about who that is, and is another
        one in every database."""
        self.ensure_one()
        env = self.env(su=True)
        database = env["ir.config_parameter"].get_param("database.uuid")
        return hmac(env, "pan_field_service_offline", (database, self.id))[:32]
