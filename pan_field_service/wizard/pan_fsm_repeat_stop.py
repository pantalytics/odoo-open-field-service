# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PanFsmRepeatStop(models.TransientModel):
    """Cancel one visit or this and the later ones, or stop the series. Only what is
    still a plan is cancelled: work that was started, signed or done stays."""

    _name = "pan.fsm.repeat.stop"
    _description = "Stop recurring visits"

    repeat_id = fields.Many2one(
        "pan.fsm.repeat", required=True, readonly=True, ondelete="cascade"
    )
    order_id = fields.Many2one("fsm.order", readonly=True, ondelete="cascade")
    visits = fields.Selection(
        [("this", "This visit"), ("later", "This and later visits")],
        default="this",
        required=True,
    )
    planned = fields.Selection(
        [("keep", "Keep them"), ("cancel", "Cancel them")],
        string="Planned visits",
        default="keep",
        required=True,
    )

    def _pan_open(self, series, order=None):
        asked = self.create(
            {"repeat_id": series.id, "order_id": order.id if order else False}
        )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Cancel Order") if order else self.env._("Stop"),
            "res_model": self._name,
            "res_id": asked.id,
            "views": [(False, "form")],
            "target": "new",
        }

    def action_confirm(self):
        self.ensure_one()
        series, order = self.repeat_id, self.order_id
        series._pan_check_planner()
        if not order:
            series._pan_stop(cancel=self.planned == "cancel")
            return True
        order.check_access("write")
        order._pan_check_open()  # somebody closed it meanwhile
        # Of the order, not what the dialog was made with.
        if self.visits == "later" and order.pan_repeat_id:
            order.pan_repeat_id._pan_stop(cancel=True, order=order)
        order.action_cancel()
        return True
