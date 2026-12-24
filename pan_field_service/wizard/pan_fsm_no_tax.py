# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class PanFsmNoTax(models.TransientModel):
    """Create invoice asks: these products have no sales tax, and the company
    has a default one. Forgotten, or meant?"""

    _name = "pan.fsm.no.tax"
    _description = "Invoice a work order without sales tax"

    order_id = fields.Many2one("fsm.order", required=True, ondelete="cascade")
    product_ids = fields.Many2many(
        "product.product", string="No sales tax on", readonly=True
    )
    can_set = fields.Boolean(compute="_compute_can_set")

    @api.depends_context("uid")
    def _compute_can_set(self):
        self.can_set = self.env["product.product"].has_access("write")

    def action_set_tax(self):
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": self.env._("Products"),
            "res_model": "product.product",
        }
        if len(self.product_ids) == 1:
            return {**action, "views": [(False, "form")], "res_id": self.product_ids.id}
        return {
            **action,
            "views": [(False, "list"), (False, "form")],
            "domain": [("id", "in", self.product_ids.ids)],
        }

    def action_without_tax(self):
        self.ensure_one()
        return self.order_id._pan_create_invoice(without_tax=True)
