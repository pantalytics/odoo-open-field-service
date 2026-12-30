# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.addons.pan_field_service.tests.common import FieldServiceCase
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged


@tagged("post_install", "-at_install")
class TestTicket(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        both = "fieldservice.group_fsm_dispatcher,helpdesk_mgmt.group_helpdesk_user"
        cls.planner = new_test_user(cls.env, login="planner", groups=both)
        cls.agent = new_test_user(
            cls.env, login="agent", groups="helpdesk_mgmt.group_helpdesk_user"
        )
        cls.ticket = cls.env["helpdesk.ticket"].create(
            {
                "name": "Pump leaks",
                "description": "<p>Water under the pump.</p>",
                "partner_id": cls.customer.id,
            }
        )

    def buttons(self, user):
        arch = self.env["helpdesk.ticket"].with_user(user).get_view(False, "form")
        names = etree.fromstring(arch["arch"]).xpath("//button/@name")
        return {name for name in names if "work_order" in name}

    def press(self, ticket, shown):
        """The button, on a screen that shows this many orders."""
        ticket = ticket.with_context(pan_work_order_count=shown)
        return ticket.pan_action_create_work_order()["res_id"]

    def test_pressed_twice(self):
        ticket = self.ticket.with_user(self.planner)
        first = self.press(ticket, shown=0)
        messages = len(ticket.message_ids)
        self.assertEqual(self.press(ticket, shown=0), first, "a second tab")
        self.assertEqual(len(ticket.message_ids), messages)
        second = self.press(ticket, shown=1)
        self.assertNotEqual(second, first, "on purpose")
        self.assertEqual(self.press(ticket, shown=1), second)
        self.assertEqual(ticket.pan_work_order_count, 2)

    def test_the_button_says_what_it_shows(self):
        arch = (
            self.env["helpdesk.ticket"].with_user(self.planner).get_view(False, "form")
        )
        button = etree.fromstring(arch["arch"]).xpath(
            "//button[@name='pan_action_create_work_order']"
        )
        self.assertIn("pan_work_order_count", button[0].get("context"))

    def test_again_without_a_screen(self):
        """An AI, or the Actions menu: the open one, and a new one when all are closed."""
        ticket = self.ticket.with_user(self.planner)
        first = ticket.pan_action_create_work_order()["res_id"]
        self.assertEqual(ticket.pan_action_create_work_order()["res_id"], first)
        self.env["fsm.order"].browse(first).action_cancel()
        self.assertNotEqual(ticket.pan_action_create_work_order()["res_id"], first)

    def test_from_the_ticket_and_back(self):
        ticket = self.ticket.with_user(self.planner)
        action = ticket.pan_action_create_work_order()
        order = self.env["fsm.order"].with_user(self.planner).browse(action["res_id"])
        self.assertEqual(order.pan_title, "Pump leaks")
        self.assertIn("Water under the pump", order.description)
        self.assertEqual(order.pan_customer_id, self.customer)
        self.assertEqual(order.pan_ticket_id, ticket)
        self.assertEqual(ticket.pan_work_order_ids, order)
        self.assertEqual(ticket.pan_work_order_count, 1)
        self.assertEqual(ticket.pan_action_view_work_orders()["res_id"], order.id)
        # An order that comes from something else with the same number.
        other = self.order()
        other.write({"pan_source_model": "res.partner", "pan_source_id": ticket.id})
        self.assertFalse(other.pan_ticket_id)
        self.assertEqual(ticket.pan_work_order_ids, order)
        second = self.press(ticket, shown=1)
        found = ticket.pan_action_view_work_orders()["domain"]
        self.assertEqual(order.search(found).ids, sorted([order.id, second]))
        self.ticket.unlink()
        self.assertFalse(order.pan_ticket_id)

    def test_where_the_ticket_is_about(self):
        Partner = self.env["res.partner"]
        site, books = Partner.create(
            [
                {"name": name, "type": kind, "parent_id": self.customer.id}
                for name, kind in (("Quay", "delivery"), ("Books", "invoice"))
            ]
        )

        def at(**values):
            ticket = self.ticket.copy(values).with_user(self.planner)
            order = ticket.pan_action_create_work_order()["res_id"]
            return self.env["fsm.order"].browse(order).location_id

        self.assertEqual(at(partner_id=books.id), self.location)
        self.assertEqual(at(partner_id=site.id).partner_id, site)
        if "fsm_location_id" in self.ticket._fields:
            second = self.env["fsm.location"].create(
                {"name": "Second", "owner_id": self.customer.id}
            )
            self.assertEqual(at(fsm_location_id=second.id), second)

    def test_a_merged_ticket(self):
        """Helpdesk Pro says which ticket goes on: the work goes with it."""
        if "pan_merged_into_id" not in self.ticket._fields:
            self.skipTest("Helpdesk Pro is not installed")
        other = self.ticket.copy()
        order = other.with_user(self.planner).pan_action_create_work_order()["res_id"]
        both = self.ticket | other
        merge = self.env["helpdesk.ticket.merge"].with_user(self.planner)
        merge = merge.with_context(active_ids=both.ids)
        merge.create({"dst_ticket_id": self.ticket.id}).merge_tickets()
        self.assertEqual(self.ticket.pan_work_order_ids.ids, [order])
        self.assertEqual(self.ticket.pan_work_order_ids.pan_ticket_id, self.ticket)

    def test_no_customer(self):
        self.ticket.partner_id = False
        with self.assertRaisesRegex(UserError, "Set the customer"):
            self.ticket.with_user(self.planner).pan_action_create_work_order()

    def test_who_sees_the_buttons(self):
        both = {"pan_action_create_work_order", "pan_action_view_work_orders"}
        self.assertEqual(self.buttons(self.planner), both)
        self.assertFalse(self.buttons(self.agent))
        with self.assertRaises(AccessError):
            self.ticket.with_user(self.agent).pan_action_create_work_order()

    def test_who_has_no_field_service(self):
        """An agent, or their AI, reads a ticket with every field it has."""
        self.ticket.with_user(self.planner).pan_action_create_work_order()
        ours = {"pan_work_order_ids", "pan_work_order_count"}
        ticket = self.ticket.with_user(self.agent)
        self.assertFalse(ours & set(ticket.fields_get()))
        views = ticket.get_views([(False, "form")])["models"][ticket._name]
        self.assertFalse(ours & set(views["fields"]))
        self.assertLessEqual(ours, set(ticket.with_user(self.planner).fields_get()))

    def test_who_has_no_helpdesk(self):
        """The order opens, without its ticket."""
        action = self.ticket.with_user(self.planner).pan_action_create_work_order()
        user = new_test_user(
            self.env, login="fsm", groups="fieldservice.group_fsm_dispatcher"
        )
        order = self.env["fsm.order"].with_user(user).browse(action["res_id"])
        arch = etree.fromstring(order.get_view(False, "form")["arch"])
        self.assertFalse(arch.xpath("//field[@name='pan_ticket_id']"))
        self.assertTrue(order.web_read({"display_name": {}, "pan_customer_id": {}}))
