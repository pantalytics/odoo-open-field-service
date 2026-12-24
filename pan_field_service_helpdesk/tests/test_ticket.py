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
        second = ticket.pan_action_create_work_order()["res_id"]
        found = ticket.pan_action_view_work_orders()["domain"]
        self.assertEqual(order.search(found).ids, sorted([order.id, second]))
        self.ticket.unlink()
        self.assertFalse(order.pan_ticket_id)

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
