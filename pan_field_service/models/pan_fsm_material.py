# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class PanFsmMaterial(models.Model):
    """What was used on site: on the report, out of stock and on the invoice."""

    _name = "pan.fsm.material"
    _description = "Work order material"
    _order = "id"
    _rec_name = "product_id"

    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    product_id = fields.Many2one(
        "product.product",
        required=True,
        ondelete="restrict",
        domain=[("sale_ok", "=", True)],
    )
    quantity = fields.Float(default=1, digits="Product Unit", required=True)
    uom_id = fields.Many2one(related="product_id.uom_id", string="Unit")
    delivered = fields.Float(
        digits="Product Unit", readonly=True, copy=False, string="Taken from stock"
    )

    _quantity_positive = models.Constraint(
        "CHECK (quantity > 0)", "Fill in how many were used."
    )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            vals_list = [{**vals, "delivered": 0} for vals in vals_list]
        materials = super().create(vals_list)
        materials.order_id._pan_check_not_signed_off()
        materials.order_id._pan_deliver_when_done()
        return materials

    def write(self, vals):
        self.order_id._pan_check_not_signed_off()
        if not self.env.su and "delivered" in vals:
            vals = {name: value for name, value in vals.items() if name != "delivered"}
        if {"product_id", "order_id"} & set(vals):
            self._pan_check_not_used(vals)
        res = super().write(vals)
        if "quantity" in vals:
            self.order_id._pan_deliver_when_done()
        return res

    def unlink(self):
        self.order_id._pan_check_not_signed_off()
        self._pan_check_not_used({})
        return super().unlink()

    def _pan_check_not_used(self, vals):
        for material in self:
            if vals.get("product_id") == material.product_id.id:
                continue
            if material.delivered or material._pan_invoiced():
                raise UserError(
                    self.env._(
                        "%s left the stock or is on an invoice already. Correct it there.",
                        material.product_id.display_name,
                    )
                )

    def _pan_invoiced(self):
        """How many are on invoices, less what was credited. Counted as the
        hours are: a draft invoice counts, a draft credit note does not, and a
        credit note at a lower price is a discount."""
        self.ensure_one()
        lines = self.env["account.move.line"].sudo()
        lines = lines.search([("pan_fsm_material_id", "=", self.id)])
        total = 0
        for invoice in lines.move_id:
            if invoice.move_type != "out_invoice" or invoice.state == "cancel":
                continue
            billed = lines.filtered(lambda li, m=invoice: li.move_id == m)
            price = min(self._pan_price(li) for li in billed)
            digits = invoice.currency_id.decimal_places
            back = lines.filtered(
                lambda li, m=invoice, p=price, d=digits: (
                    li.move_id.move_type == "out_refund"
                    and li.move_id.state == "posted"
                    and li.move_id.reversed_entry_id == m
                    and float_compare(self._pan_price(li), p, precision_digits=d) >= 0
                )
            )
            total += max(self._pan_count(billed) - self._pan_count(back), 0)
        return total

    def _pan_count(self, lines):
        unit = self.product_id.uom_id
        return sum(
            li.product_uom_id._compute_quantity(li.quantity, unit, round=False)
            if li.product_uom_id
            else li.quantity
            for li in lines
        )

    def _pan_price(self, line):
        count = self._pan_count(line)
        amount = line.price_unit * line.quantity * (1 - line.discount / 100)
        return amount / count if count else 0

    def _pan_to_invoice(self):
        self.ensure_one()
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        left = self.quantity - self._pan_invoiced()
        return left if float_compare(left, 0, precision_digits=digits) > 0 else 0
