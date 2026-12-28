# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare

from .fsm_order_signed import quantity_text
from .importing import is_import


class PanFsmMaterial(models.Model):
    """What was used on site: on the report, out of stock and on the invoice."""

    _name = "pan.fsm.material"
    _description = "Work order material"
    _inherit = ["pan.fsm.resend"]
    _order = "id"
    _rec_name = "product_id"
    _check_company_auto = True

    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    company_id = fields.Many2one(related="order_id.company_id")
    product_id = fields.Many2one(
        "product.product",
        required=True,
        ondelete="restrict",
        domain=[("sale_ok", "=", True)],
        check_company=True,
    )
    quantity = fields.Float(default=1, digits="Product Unit", required=True)
    uom_id = fields.Many2one(related="product_id.uom_id", string="Unit")

    # Zero: it was taken along and not used after all.
    _quantity_positive = models.Constraint(
        "CHECK (quantity >= 0)", "Fill in how many were used."
    )
    # Sent again while the first is still being saved.
    _once = models.UniqueIndex("(order_id, pan_key)", "This is saved already.")

    @api.model_create_multi
    def create(self, vals_list):
        materials = super().create(vals_list)
        materials.order_id._pan_check_not_signed_off()
        if is_import(self.env):
            return materials  # it left the stock back then
        for material in materials:
            text = material._pan_text()
            material.order_id._pan_note_changes([(self.env._("Materials"), "", text)])
        materials.order_id._pan_sync_stock()
        return materials

    def write(self, vals):
        orders = self.sudo().order_id.with_env(self.env)
        orders._pan_check_not_signed_off()
        if {"product_id", "order_id"} & set(vals):
            for material in self:
                if (
                    vals.get("product_id") != material.product_id.id
                    or "order_id" in vals
                ):
                    material._pan_check_not_invoiced()
        moved = {"product_id", "order_id", "quantity", "lot_name"} & set(vals)
        before = [(m, m.order_id, m.product_id, m._pan_text()) for m in self]
        res = super().write(vals)
        if not moved:
            return res
        self.check_access("write")
        # On the order it went to as well.
        orders |= self.sudo().order_id.with_env(self.env)
        orders._pan_check_not_signed_off()
        self._pan_check_not_below_invoiced()
        label = self.env._("Materials")
        for material, order, _product, old in before:
            if order == material.order_id:
                order._pan_note_changes([(label, old, material._pan_text())])
            else:
                order._pan_note_changes([(label, old, "")])
                material.order_id._pan_note_changes([(label, "", material._pan_text())])
        for order in orders:
            products = {p for _m, o, p, _old in before if o == order}
            lines = self.filtered(lambda m, o=order: m.order_id == o)
            order._pan_sync_stock(products | set(lines.product_id))
        return res

    def unlink(self):
        orders = self.sudo().order_id.with_env(self.env)
        orders._pan_check_not_signed_off()
        self._pan_check_not_invoiced()
        before = [(m.order_id, m.product_id, m._pan_text()) for m in self]
        res = super().unlink()
        for order in orders:
            mine = [(p, old) for o, p, old in before if o == order]
            label = self.env._("Materials")
            order._pan_note_changes([(label, old, "") for _product, old in mine])
            order._pan_sync_stock({product for product, _old in mine})
        return res

    def _pan_text(self):
        text = f"{self.product_id.display_name} ({quantity_text(self.quantity)})"
        return f"{text} {self.lot_name}" if self.lot_name else text

    def _pan_check_not_invoiced(self):
        for material in self:
            if material._pan_invoiced():
                raise UserError(
                    self.env._(
                        "%s is on an invoice. Credit that first.",
                        material.product_id.display_name,
                    )
                )

    def _pan_check_not_below_invoiced(self):
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        for material in self:
            invoiced = material._pan_invoiced()
            if float_compare(material.quantity, invoiced, precision_digits=digits) < 0:
                raise UserError(
                    self.env._(
                        "%(count)s of %(product)s are on an invoice. Credit that first.",
                        count=quantity_text(invoiced),
                        product=material.product_id.display_name,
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
