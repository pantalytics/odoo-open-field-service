# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Set once, when the stages of the setup become everybody's.
    pan_own_stages = fields.Boolean(
        string="Own work order stages",
        help="Work orders start in this company's own first stage, not in New.",
    )
