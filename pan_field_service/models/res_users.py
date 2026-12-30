# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class ResUsers(models.Model):
    """Who leaves the company while their clock runs cannot press Stop."""

    _inherit = "res.users"

    def write(self, vals):
        if "active" in vals and not vals["active"]:
            self._pan_stop_their_clocks()
        return super().write(vals)

    def unlink(self):
        self._pan_stop_their_clocks()
        return super().unlink()

    def _pan_stop_their_clocks(self):
        clocks = self.env["pan.fsm.clock"].sudo().search([("user_id", "in", self.ids)])
        clocks.order_id._pan_stop_clocks(clocks)
