# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class FSMOrderType(models.Model):
    _inherit = "fsm.order.type"

    pan_worksheet_template_ids = fields.Many2many(
        "pan.fsm.worksheet.template",
        "pan_fsm_order_type_worksheet_rel",
        "type_id",
        "template_id",
        string="Worksheets",
        help="A work order of this type gets these worksheets.",
    )
