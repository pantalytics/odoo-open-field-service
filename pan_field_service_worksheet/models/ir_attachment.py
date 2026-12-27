# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import UserError


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    @api.model
    def _pan_signed_models(self):
        return super()._pan_signed_models() | {
            "pan.fsm.worksheet",
            "pan.fsm.worksheet.answer",
        }

    def _pan_check_signed_files(self):
        """The photo of an answer goes through the answer: that says that it was changed
        after signing."""
        orders = super()._pan_check_signed_files()
        answers = self.sudo().filtered(
            lambda a: a.res_model == "pan.fsm.worksheet.answer" and a.res_field
        )
        if answers and any(order.sudo()._pan_is_signed() for order in orders):
            raise UserError(self.env._("Change the answer on the work order."))
        return orders
