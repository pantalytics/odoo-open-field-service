# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    pan_repeat_ahead = fields.Integer(
        string="Months ahead",
        default=3,
        help="How far ahead the work orders of recurring visits are made.",
    )

    @api.constrains("pan_repeat_ahead")
    def _check_pan_repeat_ahead(self):
        for company in self:
            if not 1 <= company.pan_repeat_ahead <= 24:
                raise ValidationError(
                    self.env._("Make recurring visits 1 to 24 months ahead.")
                )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pan_mail_appointment = fields.Boolean(
        related="company_id.pan_mail_appointment", readonly=False
    )
    pan_repeat_ahead = fields.Integer(
        related="company_id.pan_repeat_ahead", readonly=False
    )
