# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PNG
from .test_material import MaterialCase


@tagged("post_install", "-at_install")
class TestCatalog(MaterialCase):
    def setUp(self):
        super().setUp()
        self.work = self.order(person=self.tech)
        self.mine = self.as_tech(self.work)

    def press(self, quantity, known=None, product=None, order=None):
        product = product or self.pump
        order = self.mine if order is None else order
        return order._update_order_line_info(product.id, quantity, pan_known=known)

    def card(self, order=None):
        order = self.mine if order is None else order
        return order._get_product_catalog_order_line_info(self.pump.ids)[self.pump.id]

    def test_opens(self):
        action = self.mine.pan_action_add_products()
        self.assertEqual(action["res_model"], "product.product")
        context = action["context"]
        self.assertEqual(context["order_id"], self.work.id)
        self.assertFalse(context["pan_show_price"])
        products = self.env["product.product"].with_user(self.tech_user)
        there = products.search(action["domain"])
        self.assertIn(self.pump, there)
        self.assertNotIn(self.work._pan_hour_product(), there)
        # The screen reads what the kanban shows, also with Inventory.
        view = self.env.ref("pan_field_service.product_view_kanban_catalog")
        arch = products.with_context(**context).get_view(view.id, "kanban")
        names = list(arch["models"]["product.product"])
        names = [n for n in names if n in products._fields]
        self.pump.with_user(self.tech_user).with_context(**context).read(names)

    def test_add_and_take_off(self):
        self.assertEqual(self.card()["quantity"], 0)
        self.assertEqual(self.press(1, [0])["quantity"], 1)
        self.assertEqual(self.press(3, [1])["quantity"], 3)
        self.assertEqual(self.card()["quantity"], 3)
        self.assertEqual(self.work.pan_material_count, 3)
        self.assertEqual(len(self.work.pan_material_ids), 1)
        self.press(0, [3])
        self.assertFalse(self.work.pan_material_ids)

    def test_sent_twice(self):
        self.press(2, [0])
        again = self.press(2, [0])
        self.assertEqual((again["quantity"], again["changed"]), (2, True))
        self.assertEqual(self.work.pan_material_count, 2)
        # The answer got lost and they pressed on.
        self.assertEqual(self.press(3, [0, 2])["quantity"], 3)

    def test_an_old_screen(self):
        self.press(2, [0])
        self.used(self.work, self.pump, 3)
        late = self.press(3, [2])
        self.assertEqual((late["quantity"], late["changed"]), (5, True))
        self.assertEqual(self.work.pan_material_count, 5)

    def test_several_lines(self):
        first = self.used(self.work, self.pump, 2)
        last = self.used(self.work, self.pump, 3)
        self.assertEqual(self.card()["quantity"], 5)
        self.press(6, [5])
        self.assertEqual((first.quantity, last.quantity), (2, 4))
        self.press(1, [6])
        self.assertEqual(self.work.pan_material_ids, first)
        self.assertEqual(first.quantity, 1)

    def test_not_under_a_signature(self):
        self.press(1, [0])
        self.mine.write({"signature": PNG, "signed_by": "Ada"})
        self.assertTrue(self.card()["readOnly"])
        self.assertEqual(
            self.mine.pan_action_add_products()["tag"], "display_notification"
        )
        with self.assertRaises(UserError):
            self.press(2, [1])
        self.assertEqual(self.work.pan_material_count, 1)

    def test_not_on_a_closed_order(self):
        self.press(1, [0])
        self.work.action_complete()
        self.assertTrue(self.card()["readOnly"])
        with self.assertRaises(UserError):
            self.press(2, [1])

    def test_whose(self):
        theirs = self.as_tech(self.order(person=self.other))
        with self.assertRaises(AccessError):
            self.press(1, [0], order=theirs)
        with self.assertRaises(AccessError):
            self.card(theirs)
        with self.assertRaises(AccessError):
            theirs.pan_action_add_products()

    def test_only_what_is_sold(self):
        self.pump.sale_ok = False
        with self.assertRaises(UserError):
            self.press(1, [0])
        with self.assertRaises(UserError):
            self.press(1, [0], product=self.work._pan_hour_product())
        # What is on the order already can still go down.
        self.pump.sale_ok = True
        self.press(2, [0])
        self.pump.sale_ok = False
        self.assertEqual(self.press(1, [2])["quantity"], 1)

    def test_no_prices_for_the_technician(self):
        self.assertEqual(self.card()["price"], 0)
        self.assertEqual(self.press(1, [0])["price"], 0)
        self.assertEqual(self.card()["price"], 0)
        self.assertEqual(self.card(self.work)["price"], 120)
        material = self.work.pan_material_ids.with_user(self.tech_user)
        for name in ("price_unit", "discount", "price_subtotal", "price_auto"):
            with self.subTest(name), self.assertRaises(AccessError):
                material.read([name])
        with self.assertRaises(AccessError):
            material.write({"price_unit": 1})
