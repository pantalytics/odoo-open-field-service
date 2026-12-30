# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class FSMOrderSignWizard(models.TransientModel):
    _inherit = "fsm.order.sign.wizard"

    # The customer signs for the time too.
    pan_duration = fields.Float(related="order_id.pan_duration")

    def action_sign(self):
        return super(
            FSMOrderSignWizard, self.with_context(pan_sign_wizard=True)
        ).action_sign()
