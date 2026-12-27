# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import Command, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from .pan_fsm_material_price import SEES_PRICES

# With more of a product with serial numbers than this somebody fills in a number
# of pieces, not the numbers.
SERIALS_AT_ONCE = 20


class FSMOrder(models.Model):
    """Materials from Odoo's product catalog, in the office and on the phone."""

    _name = "fsm.order"
    _inherit = ["fsm.order", "product.catalog.mixin"]

    def pan_action_add_products(self):
        self.ensure_one()
        self.check_access("write")
        if self.is_closed:
            return self._pan_say(self.env._("%s is already closed.", self.name))
        if self._pan_is_signed():
            return self._pan_say(self.env._("The customer signed %s.", self.name))
        return self.action_add_from_catalog()

    def action_add_from_catalog(self):
        action = super().action_add_from_catalog()
        kanban = self.env.ref("pan_field_service.product_view_kanban_catalog")
        action["views"] = [(kanban.id, "kanban"), (False, "form")]
        return action

    def _pan_sees_prices(self):
        return self.env.su or any(
            self.env.user.has_group(group) for group in SEES_PRICES.split(",")
        )

    def _get_action_add_from_catalog_extra_context(self):
        context = super()._get_action_add_from_catalog_extra_context()
        digits = self.env["decimal.precision"].precision_get
        company = self.company_id
        return context | {
            "order_id": self.id,
            "pan_show_price": self._pan_sees_prices(),
            "precision": digits("Product Unit"),
            "product_catalog_currency_id": company.currency_id.id,
            "product_catalog_digits": (16, digits("Product Price")),
        }

    def _is_readonly(self):
        self.ensure_one()
        return self.is_closed or self._pan_is_signed()

    def _pan_check_catalog(self):
        self._pan_check_open()
        self._pan_check_not_signed_off()

    def _get_product_catalog_domain(self):
        hours = self._pan_hour_product()  # those are the time worked
        return (
            super()._get_product_catalog_domain()
            & Domain("sale_ok", "=", True)
            & Domain("id", "not in", hours.ids)
        )

    def _get_product_catalog_record_lines(self, product_ids, **kwargs):
        self.check_access("read")
        lines = defaultdict(lambda: self.env["pan.fsm.material"])
        for material in self.pan_material_ids:
            if material.product_id.id in product_ids:
                lines[material.product_id] |= material
        return lines

    def _get_product_catalog_order_data(self, products, **kwargs):
        data = super()._get_product_catalog_order_data(products, **kwargs)
        prices = self._pan_prices(products) if self._pan_sees_prices() else {}
        there = self._pan_on_hand(products)
        for product in products:
            data[product.id]["price"] = prices.get(product.id, 0)
            data[product.id] |= there.get(product, {})
        return data

    def _pan_on_hand(self, products):
        """How many the technician has with them, or else the warehouse. They
        may not read that in Inventory."""
        if self.env.get("stock.warehouse") is None:
            return {}
        warehouse = self.sudo()._pan_warehouse(self.company_id)
        products = products.with_context(warehouse_id=warehouse.id)
        return {
            product: {"onHand": product.sudo().qty_available}
            for product in products
            if product.is_storable
        }

    def _update_order_line_info(self, product_id, quantity, pan_known=None, **kwargs):
        """Bring a product to ``quantity``. ``pan_known``: how many there can be
        for the screen that asks. With another number there now a colleague was
        first, or this comes from an old screen: nothing changes, and the screen
        gets the number of now. Sent twice it counts once.
        """
        self.ensure_one()
        self.check_access("write")
        self._pan_check_catalog()
        # Of two people at once the database makes the second one start over.
        self.env.cr.execute("UPDATE fsm_order SET id = id WHERE id = %s", [self.id])
        unit_digits = self.env["decimal.precision"].precision_get("Product Unit")
        quantity = round(max(float(quantity or 0), 0), unit_digits)
        product = self.env["product.product"].browse(product_id).exists()
        lines = self.pan_material_ids.filtered(lambda m: m.product_id == product)
        if not lines and not product.filtered_domain(
            self._get_product_catalog_domain()
        ):
            raise UserError(self.env._("This product can't be added here any more."))
        now = round(sum(lines.mapped("quantity")), unit_digits)
        known = pan_known is None or now in [round(n, unit_digits) for n in pan_known]
        if known and now != quantity:
            self._pan_bring_to(product, lines, quantity - now)
            now = quantity
        lines = self.pan_material_ids.filtered(lambda m: m.product_id == product)
        price = 0
        if self._pan_sees_prices():
            price = lines[:1].price_unit if lines else self._pan_prices(product)
            price = price if lines else price.get(product.id, 0)
        return {"quantity": now, "price": price, "changed": not known}

    def _pan_bring_to(self, product, lines, change):
        """Add or take off. What has a number stays as long as something else
        can go, the last one goes first."""
        unit = product.uom_id
        free = lines.filtered(lambda m: not m.lot_name)
        if change > 0:
            serial = lines[:1].lot_type == "serial" or (
                "tracking" in product._fields and product.tracking == "serial"
            )
            if serial and change <= SERIALS_AT_ONCE and change == int(change):
                zero = free.filtered(lambda m: not m.quantity)[: int(change)]
                zero.quantity = 1
                new = [1] * (int(change) - len(zero))
            elif free:
                free[-1:].quantity += change
                new = []
            else:
                new = [change]
            self.pan_material_ids = [
                Command.create({"product_id": product.id, "quantity": count})
                for count in new
            ]
            return
        left = -change
        for material in [*reversed(free), *reversed(lines - free)]:
            if unit.compare(left, 0) <= 0:
                break
            if unit.compare(material.quantity, left) > 0:
                material.quantity -= left
                break
            left -= material.quantity
            material.unlink()


class PanFsmMaterial(models.Model):
    _inherit = "pan.fsm.material"

    def _get_product_catalog_lines_data(self, parent_record=False, **kwargs):
        """All lines of one product on an order, for its card."""
        product = self.product_id
        order = parent_record or self.order_id
        price = self[:1].price_unit if order._pan_sees_prices() else 0
        return {
            "quantity": sum(self.mapped("quantity")),
            "price": price,
            "readOnly": order._is_readonly(),
            "uomDisplayName": product.uom_id.display_name,
            **order._pan_on_hand(product).get(product, {}),
        }
