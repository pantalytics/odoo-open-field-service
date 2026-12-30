# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class PanFsmFinish(models.TransientModel):
    """Asking the customer to sign by mail, and when the technician will be there."""

    _inherit = "pan.fsm.finish"

    on_my_way = fields.Boolean()
    minutes = fields.Integer(string="Minutes until you are there", default=30)
    send_to = fields.Char(string="To", compute="_compute_send_to")
    ask_customer = fields.Boolean(string="Ask the customer to sign by email")
    told = fields.Boolean()

    @api.depends("order_id", "on_my_way", "unsigned")
    def _compute_send_to(self):
        """What the technician is about to use, to see that it is right."""
        for wizard in self:
            order = wizard.order_id
            way, partner = None, order.env["res.partner"]
            if wizard.on_my_way:
                way, partner = order._pan_way_to_tell()
            elif wizard.unsigned:
                way, partner = "email", order._pan_who_to_mail()
            address = partner.phone if way == "sms" else partner.email_normalized
            wizard.send_to = f"{partner.name}, {address}" if partner else False

    def action_confirm(self):
        self.ensure_one()
        if self.on_my_way:
            return self._pan_send_on_my_way()
        if self.unsigned and self.ask_customer:
            if not self.send_to:
                raise UserError(self.order_id._pan_cannot_reach("email"))
            self = self.with_context(pan_ask_signature=True)
        return super().action_confirm()

    def _pan_send_on_my_way(self):
        if not 0 < self.minutes <= 600:
            raise UserError(self.env._("Fill in the minutes, from 1 to 600."))
        # Pressed twice, or sent again on a bad connection: one message.
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM pan_fsm_finish WHERE id = %s FOR UPDATE", [self.id]
        )
        if self.told:
            return {"type": "ir.actions.act_window_close"}
        self.told = True
        return self.order_id._pan_tell_on_my_way(self.minutes)
