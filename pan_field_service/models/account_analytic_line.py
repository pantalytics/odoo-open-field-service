# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    pan_fsm_order_id = fields.Many2one(
        "fsm.order",
        string="Work order",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
    )
