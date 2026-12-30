# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class PanFsmFinish(models.TransientModel):
    """The question Stop or Finish has to ask: when a clock that ran through
    the night was meant to stop, why nobody signed, or why it can't be done."""

    _name = "pan.fsm.finish"
    _description = "Stop or finish a work order"

    order_id = fields.Many2one("fsm.order", required=True, ondelete="cascade")
    finish = fields.Boolean()
    unsigned = fields.Boolean()
    cant_do = fields.Boolean()
    sign = fields.Boolean()
    started_at = fields.Datetime(compute="_compute_started_at")
    ask_stop = fields.Boolean(compute="_compute_started_at")
    stopped_at = fields.Datetime(string="When did you stop?")
    reason = fields.Char(string="Why?")

    # A question about an order is for who works on that order.

    @api.model_create_multi
    def create(self, vals_list):
        asked = super().create(vals_list)
        asked.order_id.check_access("write")
        return asked

    def write(self, vals):
        res = super().write(vals)
        self.order_id.check_access("write")
        return res

    def read(self, fields=None, load="_classic_read"):
        self.order_id.check_access("read")
        return super().read(fields, load)

    def web_read(self, specification):
        self.order_id.check_access("read")
        return super().web_read(specification)

    def _pan_own_clock(self):
        clocks = self.order_id.sudo().pan_clock_ids
        return clocks.filtered(lambda c: c.user_id == self.env.user)

    @api.depends("order_id")
    @api.depends_context("uid")
    def _compute_started_at(self):
        for wizard in self:
            clock = wizard._pan_own_clock()
            wizard.started_at = clock.started_at
            wizard.ask_stop = clock and clock._pan_is_forgotten()

    def action_confirm(self):
        self.ensure_one()
        order = self.order_id
        order.check_access("write")
        clock = self._pan_own_clock()
        if self.ask_stop:
            if not self.stopped_at:
                raise UserError(self.env._("Fill in when you stopped."))
            if not clock.started_at < self.stopped_at <= fields.Datetime.now():
                raise UserError(
                    self.env._("You stopped after you started, and not in the future.")
                )
            order._pan_stop_clocks(clock, at=self.stopped_at)
        elif clock and not self.finish:
            order._pan_stop_clocks(clock)
        if self.sign:
            order.pan_action_sign()  # the clocks of the others
        if self.cant_do:
            return order._pan_cant_do(self.reason)
        if not self.finish:
            return {"type": "ir.actions.act_window_close"}
        return order._pan_finish_unsigned(self.reason)
