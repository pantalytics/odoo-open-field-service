# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.addons.pan_field_service.models.importing import IMPORT
from odoo.tests import Form, tagged

from .test_material import MaterialCase

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestPrice(MaterialCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.load_a_chart()
        cls.pump.taxes_id = cls.env.company.account_sale_tax_id
        cls.hose.taxes_id = cls.env.company.account_sale_tax_id
        cls.sales = "sale.order" in cls.env

    def invoice(self, order):
        order.pan_action_create_invoice()
        lines = order.pan_material_ids
        return self.env["account.move.line"].search(
            [("pan_fsm_material_id", "in", lines.ids)], order="id desc", limit=1
        )

    def test_the_sales_price(self):
        material = self.used(self.order(), self.pump, 2)
        self.assertEqual(material.price_unit, 120)
        self.assertEqual(material.price_subtotal, 240)
        # What was agreed stays, whatever the product costs later.
        self.pump.list_price = 150
        self.assertEqual(material.price_unit, 120)
        material.product_id = self.hose
        self.assertEqual(material.price_unit, 8)

    def test_the_price_of_the_office(self):
        order = self.order()
        with Form(order) as form, form.pan_material_ids.new() as line:
            line.product_id = self.pump
            self.assertEqual(line.price_unit, 120)
            line.price_unit = 100
            line.discount = 10
            line.quantity = 3
            self.assertEqual(line.price_unit, 100)
        material = order.pan_material_ids
        self.assertEqual((material.price_unit, material.price_subtotal), (100, 270))
        # The technician adds one: the price stays.
        material.with_user(self.env.ref("base.user_admin")).quantity = 4
        self.assertEqual(material.price_unit, 100)
        order.action_complete()
        billed = self.invoice(order)
        self.assertEqual(billed.price_unit, 100)
        self.assertEqual(billed.discount, 10)
        self.assertEqual(billed.price_subtotal, 360)

    def test_given_with_the_line(self):
        material = self.env["pan.fsm.material"].create(
            {
                "order_id": self.order().id,
                "product_id": self.pump.id,
                "price_unit": 99,
                "discount": 5,
            }
        )
        material.quantity = 5
        self.assertEqual(material.price_unit, 99)

    def test_the_pricelist(self):
        _logger.info(
            "pan_field_service branch: prices %s", "on" if self.sales else "off"
        )
        self.env.user.group_ids |= self.env.ref("product.group_product_pricelist")
        pricelist = self.env["product.pricelist"].create(
            {
                "name": "Good customers",
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "compute_price": "fixed",
                            "fixed_price": 90,
                            "applied_on": "0_product_variant",
                            "product_id": self.pump.id,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "compute_price": "fixed",
                            "fixed_price": 70,
                            "min_quantity": 10,
                            "applied_on": "0_product_variant",
                            "product_id": self.pump.id,
                        },
                    ),
                ],
            }
        )
        self.customer.property_product_pricelist = pricelist
        material = self.used(self.order(person=self.tech), self.pump, 1)
        self.assertEqual(material.price_unit, 90 if self.sales else 120)
        material.with_user(self.tech_user).quantity = 10
        self.assertEqual(material.price_unit, 70 if self.sales else 120)

    def test_with_the_tax_in_it(self):
        """A customer elsewhere pays without the tax that is in the price."""
        tax = self.env["account.tax"].create(
            {"name": "In", "amount": 20, "price_include_override": "tax_included"}
        )
        none = self.env["account.tax"].create({"name": "None", "amount": 0})
        position = self.env["account.fiscal.position"].create({"name": "Elsewhere"})
        none.write(
            {
                "fiscal_position_ids": [(4, position.id)],
                "original_tax_ids": [(4, tax.id)],
            }
        )
        self.pump.taxes_id = tax
        self.customer.property_account_position_id = position
        order = self.order()
        self.used(order, self.pump, 1)
        order.action_complete()
        self.assertEqual(self.invoice(order).price_unit, 100)

    def test_the_update(self):
        """Materials of before had no price: the invoice, else the product."""
        order = self.order()
        billed = self.used(order, self.pump, 1)
        order.action_complete()
        self.invoice(order).write({"price_unit": 95, "discount": 10})
        other = self.used(self.order(), self.pump, 1)
        self.env.flush_all()
        self.env.cr.execute(
            "ALTER TABLE pan_fsm_material DROP COLUMN price_unit, "
            "DROP COLUMN price_auto, DROP COLUMN discount"
        )
        self.env.invalidate_all()
        self.registry.init_models(self.env.cr, ["pan.fsm.material"], {})
        self.env["pan.fsm.material"].flush_model()
        self.assertEqual((billed.price_unit, billed.discount), (95, 10))
        self.assertEqual((other.price_unit, other.discount), (120, 0))
        other.quantity = 2
        self.assertEqual(other.price_unit, 120)

    def test_moved_here_from_another_system(self):
        """Work of last year: no note, no delivery, and the price it had."""
        order = self.order(person=self.tech)
        order.action_complete()
        messages = order.message_ids
        Material = self.env["pan.fsm.material"]
        values = {"order_id": order.id, "product_id": self.pump.id, "price_unit": 80}
        old = Material.with_context(pan_material_import=IMPORT).create(values)
        self.assertEqual((old.price_unit, order.message_ids), (80, messages))
        self.assertFalse(order.pan_delivery_ids)
        # Over RPC nobody has that object.
        Material.with_context(pan_material_import="IMPORT").create(values)
        self.assertNotEqual(order.message_ids, messages)
