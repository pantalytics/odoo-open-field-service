# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models


class PanFsmOfflineStretch(models.Model):
    """From when to when somebody worked, of every Start and Stop. The order has only the
    hours added up, and a moment that comes in later may not be in time that is on
    another order already."""

    _name = "pan.fsm.offline.stretch"
    _description = "Time from Start to Stop"
    _order = "started_at"

    user_id = fields.Many2one(
        "res.users", required=True, index=True, ondelete="cascade"
    )
    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    started_at = fields.Datetime(required=True)
    stopped_at = fields.Datetime(required=True)

    @api.model
    def _pan_between(self, start, stop):
        """Of the user, what overlaps with start to stop."""
        return self.sudo().search(
            [
                ("user_id", "=", self.env.uid),
                ("started_at", "<", stop),
                ("stopped_at", ">", start),
            ],
            order="stopped_at desc",
            limit=1,
        )

    @api.autovacuum
    def _gc_old(self):
        old = fields.Datetime.now() - timedelta(days=90)
        self.search([("stopped_at", "<", old)]).unlink()
