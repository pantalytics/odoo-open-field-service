# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from lxml import html

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

from .common import PNG, FieldServiceCase


class PortalCase(FieldServiceCase, HttpCase):
    """Ada's company with two people who sign in, and another customer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.make_employees()
        Partner = cls.env["res.partner"]
        cls.ada = cls.portal("ada", parent_id=cls.customer.id)
        cls.bert = cls.portal("bert", parent_id=cls.customer.id)
        cls.stranger = cls.portal("stranger")
        cls.contact = Partner.create(
            {
                "name": "Cora Contact",
                "email": "cora@customer.example.com",
                "parent_id": cls.customer.id,
            }
        )

    @classmethod
    def portal(cls, login, **values):
        user = new_test_user(
            cls.env,
            login=login,
            name=login.capitalize(),
            email=f"{login}@example.com",
            groups="base.group_portal",
            tz="Europe/Amsterdam",
        )
        user.partner_id.write(values)
        return user

    def done(self, **values):
        values.setdefault("resolution", "<p>Replaced the valve</p>")
        values.setdefault("person", self.tech)
        order = self.order(**values)
        order.action_complete()
        return order

    def asked(self, **values):
        order = self.done(**values)
        order.with_user(self.tech_user).pan_action_ask_signature()
        return order

    def link(self, order, **more):
        token = order.sudo().pan_portal_token
        more = "".join(f"&{key}={value}" for key, value in more.items())
        return f"/my/work_orders/{order.id}?access_token={token}{more}"

    def text(self, response):
        page = html.fromstring(response.text)
        return " ".join(" ".join(page.xpath("//div[@id='wrap']")[0].itertext()).split())

    def get(self, url, status=200):
        response = self.url_open(url)
        self.assertEqual(response.status_code, status)
        return self.text(response)

    def sign_url(self, page_url):
        page = html.fromstring(self.url_open(page_url).text)
        props = page.xpath("//owl-component[@name='portal.signature_form']/@props")
        self.assertTrue(props, "there is a place to sign")
        return json.loads(props[0])["callUrl"]

    def sign(self, url, name="Ada Lovelace", signature=PNG.decode()):
        return self.make_jsonrpc_request(url, {"name": name, "signature": signature})


@tagged("post_install", "-at_install")
class TestPortal(PortalCase):
    def test_next_to_an_app_with_orders_of_its_own(self):
        """The breadcrumbs of every app read the variables of our page. Purchase takes `order` for one of its own and
        asks for its state."""
        self.env["ir.ui.view"].create(
            {
                "name": "Breadcrumbs of another app",
                "type": "qweb",
                "mode": "extension",
                "inherit_id": self.env.ref("portal.portal_breadcrumbs").id,
                "arch": """<xpath expr="//ol[hasclass('o_portal_submenu')]" position="inside">
                    <li t-if="order and order.state == 'sent'">Quotation</li>
                </xpath>""",
            }
        )
        order = self.asked(pan_title="Boiler")
        self.assertIn("Boiler", self.get(self.link(order)))

    def test_who_sees_an_order(self):
        order = self.order(person=self.tech, pan_title="Boiler")
        Order = self.env["fsm.order"]
        for user, sees in ((self.ada, True), (self.bert, True), (self.stranger, False)):
            mine = Order._pan_portal_domain(user.partner_id)
            self.assertEqual(order in Order.search(mine), sees, user.name)
        # Who is there, of another company, and their colleagues.
        self.location.contact_id = self.stranger.partner_id
        self.assertIn(
            order, Order.search(Order._pan_portal_domain(self.stranger.partner_id))
        )
        self.authenticate("stranger", "stranger")
        self.assertIn("Boiler", self.get(f"/my/work_orders/{order.id}"))

    def test_not_what_is_still_being_planned(self):
        orders = {
            "no worker": self.order(),
            "no time": self.order(person=self.tech, start=None),
            "planned": self.order(person=self.tech),
            "done": self.done(start=None),
        }
        self.authenticate("ada", "ada")
        page = self.get("/my/work_orders")
        for what, order in orders.items():
            with self.subTest(what):
                sees = what in ("planned", "done")
                self.assertEqual(order.name in page, sees)
                answer = self.url_open(f"/my/work_orders/{order.id}")
                self.assertEqual("/work_orders/" in answer.url, sees)

    def test_another_customer(self):
        order = self.asked()
        self.authenticate("stranger", "stranger")
        self.assertNotIn(order.name, self.get("/my/work_orders"))
        for path in ("", "/pdf"):
            answer = self.url_open(f"/my/work_orders/{order.id}{path}")
            self.assertTrue(answer.url.endswith("/my"), answer.url)
        said = self.sign(f"/my/work_orders/{order.id}/sign?seen=x")
        self.assertIn("does not work", said["error"])
        self.assertFalse(order.signature)

    def test_a_visitor_without_a_link(self):
        order = self.asked()
        for path in ("", "/pdf"):
            answer = self.url_open(f"/my/work_orders/{order.id}{path}")
            self.assertIn("/web/login", answer.url)
        self.assertIn("/web/login", self.url_open("/my/work_orders").url)

    def test_what_is_not_for_the_customer(self):
        """Before the work is done not what the technician types, and never the notes."""
        order = self.order(
            person=self.tech,
            pan_title="Boiler",
            description="<p>It leaks</p>",
            resolution="<p>Half a sentence</p>",
            todo="<p>Bad payer, ask cash</p>",
        )
        order.message_post(body="Internal: difficult customer")
        self.authenticate("ada", "ada")
        url = f"/my/work_orders/{order.id}"
        page = self.get(url)
        for word in ("Boiler", "It leaks", "Tess Technician", "Keizersgracht 1"):
            self.assertIn(word, page)
        self.assertIn("Thursday, December 10, 2026, 09:00 AM", page)
        self.assertNotIn("Half a sentence", page)
        self.assertNotIn("Download", page)
        self.assertTrue(self.url_open(url + "/pdf").url.endswith("/my"))
        product = self.env["product.product"].create(
            {"name": "Valve", "list_price": 4321.0, "type": "consu"}
        )
        order.pan_material_ids = [(0, 0, {"product_id": product.id, "quantity": 2})]
        order.action_complete()
        page = self.get(url)
        for word in ("Half a sentence", "Valve", "Time worked", "Download", "Done"):
            self.assertIn(word, page)
        for word in ("Bad payer", "difficult customer", "4321", "4,321", "$"):
            self.assertNotIn(word, page)
        self.assertEqual(self.url_open(url + "/pdf").status_code, 200)

    def test_a_cancelled_order(self):
        order = self.order(person=self.tech)
        order.action_cancel()
        self.authenticate("ada", "ada")
        self.assertIn("Cancelled", self.get(f"/my/work_orders/{order.id}"))

    def test_search_sort_and_pages(self):
        for number in range(85):
            self.order(person=self.tech, pan_title=f"Visit {number}")
        done = self.done(pan_title="Gutter", start="2026-12-11 08:00:00")
        self.authenticate("ada", "ada")
        self.assertIn("Gutter", self.get("/my/work_orders"))
        self.assertNotIn("Gutter", self.get("/my/work_orders/page/2"))
        self.assertNotIn("Gutter", self.get("/my/work_orders?filterby=open"))
        for query in (
            "search=gutt",
            "search=gutt&search_in=subject",
            f"search={done.name}&search_in=name",
            "filterby=done&sortby=name",
        ):
            page = self.get(f"/my/work_orders?{query}")
            self.assertIn("Gutter", page, query)
            self.assertNotIn("Visit", page, query)
        self.assertIn(
            "Gutter",
            self.get("/my/work_orders?search=keizers&search_in=location"),
        )
        self.assertIn("no work orders", self.get("/my/work_orders?search=zzz"))
        # Somebody else's order is not found by asking for it.
        self.get("/my/work_orders?sortby=x&filterby=y&search_in=z&page=9")

    def test_the_home_page(self):
        self.order(person=self.tech)
        for login, number in (("ada", 1), ("stranger", 0)):
            self.authenticate(login, login)
            self.assertIn("/my/work_orders", self.url_open("/my").text)
            counted = self.make_jsonrpc_request(
                "/my/counters", {"counters": ["pan_work_order_count"]}
            )
            self.assertEqual(counted["pan_work_order_count"], number)

    def test_ocas_portal_next_to_it(self):
        """One entry: ours, for who has orders in it."""
        self.order(person=self.tech)
        for login, hidden in (("ada", True), ("stranger", False)):
            self.authenticate(login, login)
            counted = self.make_jsonrpc_request(
                "/my/counters", {"counters": ["fsm_order_count"]}
            )
            self.assertEqual(counted.get("fsm_order_count") == 0, hidden)

    def test_a_colleague_sees_no_more_than_in_odoo(self):
        order = self.order(person=self.tech)
        new_test_user(self.env, login="clerk", groups="base.group_user")
        clerk = self.env["res.users"].search([("login", "=", "clerk")])
        clerk.partner_id.parent_id = self.customer
        self.authenticate("clerk", "clerk")
        # Without any other app that is nothing; a module can give the right to read.
        Order = self.env["fsm.order"].with_user(clerk)
        reads = Order.has_access("read") and order in Order.search([])
        self.assertEqual(order.name in self.get("/my/work_orders"), reads)
        answer = self.url_open(f"/my/work_orders/{order.id}")
        self.assertEqual("/work_orders/" in answer.url, reads)

    def test_no_right_on_the_models(self):
        order = self.asked()
        for model in (
            "fsm.order",
            "fsm.location",
            "pan.fsm.photo",
            "pan.fsm.material",
            "pan.fsm.finish",
        ):
            Model = self.env[model].with_user(self.ada)
            for right in ("read", "write", "create", "unlink"):
                if model.startswith("fsm") and "portal_visible" in (
                    self.env["fsm.stage"]._fields
                ):
                    continue  # OCA's fieldservice_portal gives read
                self.assertFalse(Model.has_access(right), f"{model} {right}")
        with self.assertRaises(AccessError):
            order.with_user(self.ada).pan_action_ask_signature()

    def test_the_token_is_nobodys(self):
        order = self.asked()
        for user in (self.tech_user, self.env.ref("base.user_admin")):
            with self.assertRaises(AccessError):
                order.with_user(user).read(["pan_portal_token"])
            with self.assertRaises(AccessError):
                order.with_user(user).write({"pan_sign_asked_on": False})
        found = order.with_user(self.tech_user).message_ids.mapped("body")
        self.assertNotIn(order.sudo().pan_portal_token, " ".join(found))

    def test_another_company(self):
        company = self.env["res.company"].create({"name": "Second"})
        order = self.order(person=self.tech)
        self.env.cr.execute(
            "UPDATE fsm_order SET company_id = %s WHERE id = %s", [company.id, order.id]
        )
        self.env.invalidate_all()
        self.authenticate("ada", "ada")
        self.assertNotIn(order.name, self.get("/my/work_orders"))
