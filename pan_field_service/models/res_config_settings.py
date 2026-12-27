# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pan_mail_appointment = fields.Boolean(
        related="company_id.pan_mail_appointment", readonly=False
    )
