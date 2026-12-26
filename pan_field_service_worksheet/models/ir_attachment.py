# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    @api.model
    def _pan_signed_models(self):
        return super()._pan_signed_models() | {
            "pan.fsm.worksheet",
            "pan.fsm.worksheet.answer",
        }
