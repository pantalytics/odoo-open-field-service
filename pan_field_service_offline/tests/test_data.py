# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
from datetime import datetime

from odoo.tests import tagged

from ..models import fsm_order_data
from .common import PNG, OfflineCase, Phone


@tagged("post_install", "-at_install")
class TestData(OfflineCase):
    """What goes along on the phone: their own work, and no more than that."""

    def data(self, user=None):
        user = user or self.tech_user
        with self.at("2026-12-10 07:00:00"):
            data = self.env["fsm.order"].with_user(user)._pan_offline_data()
        json.dumps(data)  # nothing the browser cannot read
        return data

    def ids(self, user=None):
        return [order["id"] for order in self.data(user)["orders"]]

    def test_which_orders(self):
        today = self.order(person=self.tech)
        week = self.order(person=self.tech, start="2026-12-16 08:00:00")
        unplanned = self.order(person=self.tech, start=False)
        helper = self.order(person=self.other, person_ids=self.tech.ids)
        far = self.order(person=self.tech, start="2027-03-01 08:00:00")
        foreign = self.order(person=self.other)
        closed = self.order(person=self.tech)
        closed.stage_id = closed._pan_stage("fieldservice.fsm_stage_cancelled")
        ids = self.ids()
        for order in today, week, unplanned, helper:
            self.assertIn(order.id, ids)
        for order in far, foreign, closed:
            self.assertNotIn(order.id, ids)

    def test_what_is_on_an_order(self):
        order = self.order(
            person=self.tech,
            pan_title="Boiler",
            description="<p>Leaks<br>a lot</p>",
            todo="<p>Bring a ladder</p>",
        )
        order.pan_photo_ids = [(0, 0, {"image_1920": PNG, "name": "Before"})]
        [found] = [o for o in self.data()["orders"] if o["id"] == order.id]
        self.assertEqual(found["title"], "Boiler")
        self.assertEqual(found["customer"], "Ada Customer")
        self.assertEqual(found["phone"], "+31 20 123 4567")
        self.assertIn("Keizersgracht 1", found["address"])
        self.assertTrue(found["route"].startswith("https://"))
        self.assertEqual(found["request"], "Leaks\na lot")
        self.assertEqual(found["instructions"], "Bring a ladder")
        self.assertEqual(found["planned"], "2026-12-10T08:00:00Z")
        [photo] = found["photos"]
        self.assertEqual(photo["name"], "Before")
        self.assertTrue(photo["image"])

    def test_a_clock_that_runs(self):
        order = self.order(person=self.tech)
        order.person_ids = self.tech | self.other
        with self.at("2026-12-10 06:00:00"):
            order.with_user(self.other_user).pan_action_start()
            self.as_tech(order).pan_action_start()
        [found] = self.data()["orders"]
        self.assertEqual(found["clock"], "2026-12-10T06:00:00Z")
        self.assertEqual(found["others"], ["Otto Other"])

    def test_products(self):
        Product = self.env["product.product"]
        used = Product.create({"name": "ZZZ used"})
        other_company = self.env["res.company"].create({"name": "Elsewhere"})
        hidden = Product.create({"name": "AAA", "company_id": other_company.id})
        bought = Product.create({"name": "AAA bought", "sale_ok": False})
        order = self.order(person=self.tech)
        order.pan_material_ids = [(0, 0, {"product_id": used.id})]
        data = self.data()
        self.assertEqual(data["products"][0]["id"], used.id)
        self.assertEqual(set(data["products"][0]), {"id", "name", "uom", "company"})
        ids = [product["id"] for product in data["products"]]
        self.assertNotIn(hidden.id, ids)
        self.assertNotIn(bought.id, ids)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(len(ids), fsm_order_data.MOST_PRODUCTS)

    def test_no_password_or_price(self):
        self.order(person=self.tech)
        text = json.dumps(self.data())
        for word in "password", "price", "csrf", "session", self.customer.email:
            self.assertNotIn(word, text)

    def test_an_owner_is_another_one_for_everybody(self):
        owner = self.tech_user._pan_offline_owner()
        self.assertEqual(owner, self.tech_user._pan_offline_owner())
        self.assertNotEqual(owner, self.other_user._pan_offline_owner())
        self.env["ir.config_parameter"].sudo().set_param("database.uuid", "copy")
        self.assertNotEqual(owner, self.tech_user._pan_offline_owner())

    def test_words_in_their_language(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.tech_user.lang = "nl_NL"
        orders = self.env["fsm.order"].with_user(self.tech_user)
        data = orders.with_context(lang="nl_NL")._pan_offline_data()
        self.assertEqual(data["texts"]["Not planned"], "Niet gepland")
        self.assertEqual(data["decimal_point"], ",")

    def test_nobody_to_start(self):
        """Why Start is refused, before they are on their way."""
        order = self.order(person=self.tech)
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.env["hr.employee"].search(
                [("user_id", "=", self.tech_user.id)]
            ).user_id = False
            self.assertTrue(Phone(self, order).shown["no_start"])
        else:
            self.assertEqual(Phone(self, order).shown["no_start"], "")

    def test_the_time_is_utc(self):
        self.assertEqual(
            fsm_order_data.iso(datetime(2026, 7, 1, 8)), "2026-07-01T08:00:00Z"
        )
