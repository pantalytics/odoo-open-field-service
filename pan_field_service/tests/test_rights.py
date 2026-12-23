# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged
from odoo.tools import file_path

from .common import PNG
from .test_two_people import ClockCase

_logger = logging.getLogger(__name__)


class TestRights(ClockCase):
    def user(self, login, group):
        return new_test_user(self.env, login=login, groups=group)

    def test_the_link_to_an_invoice(self):
        order = self.order(person=self.tech)
        vals = {"invoice_lines": [(5,)]}
        with self.assertRaises(AccessError):
            order.with_user(self.planner).write(vals)
        with self.assertRaises(AccessError):
            order.with_user(self.planner).create(
                {"location_id": self.location.id, "invoice_lines": [(4, 1)]}
            )
        self.planner.group_ids |= self.env.ref("account.group_account_invoice")
        order.with_user(self.planner).write(vals)

    def test_the_contact_of_a_worker(self):
        partner = self.other_user.partner_id
        with self.assertRaises(AccessError):
            self.tech.with_user(self.planner).partner_id = partner
        # The same contact is no change.
        self.tech.with_user(self.planner).partner_id = self.tech.partner_id
        manager = self.user("boss", "fieldservice.group_fsm_manager")
        new = self.env["res.partner"].create({"name": "Tess at work"})
        self.tech.with_user(manager).partner_id = new
        self.assertEqual(self.tech.partner_id, new)

    def test_the_owner_of_a_location(self):
        owner = self.env["res.partner"].create({"name": "New owner"})
        own = self.user("own", "fieldservice.group_fsm_user_own")
        with self.assertRaises(AccessError):
            self.location.with_user(own).owner_id = owner
        self.location.with_user(own).write({"owner_id": self.customer.id})
        self.location.with_user(self.planner).owner_id = owner
        self.assertEqual(self.location.owner_id, owner)

    def test_a_question_about_somebody_elses_order(self):
        Finish = self.env["pan.fsm.finish"].with_user(self.tech_user)
        theirs = self.order(person=self.other)
        with self.assertRaises(AccessError):
            Finish.create({"order_id": theirs.id})
        asked = Finish.create({"order_id": self.order(person=self.tech).id})
        with self.assertRaises(AccessError):
            asked.order_id = theirs
        mine = asked.order_id
        self.env.flush_all()
        mine.sudo().person_id = self.other
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            asked.web_read({"started_at": {}})

    def test_one_label_per_field(self):
        labels = {}
        order = self.env["fsm.order"]
        for name, field in order._fields.items():
            if name.startswith("pan_"):
                labels.setdefault(field.string, []).append(name)
        self.assertFalse({k: v for k, v in labels.items() if len(v) > 1})


class TestAUserWhoLeft(ClockCase):
    def test_the_clock_of_a_deleted_user(self):
        order = self.order(person=self.tech)
        self.run_clock(order, self.tech_user, "2026-12-10 08:00:00")
        user = self.tech_user
        with self.at("2026-12-10 09:00:00"):
            user.active = False
        self.assertFalse(order.pan_timer_running or order.pan_clock_ids)
        self.assertAlmostEqual(order.pan_duration, 1)

    def test_the_update_stops_a_clock_of_nobody(self):
        order = self.order(person=self.tech)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE fsm_order SET pan_timer_running = true, pan_started_by_id = NULL"
            " WHERE id = %s",
            [order.id],
        )
        self.env.invalidate_all()
        path = file_path("pan_field_service/migrations/19.0.1.6.1/post-migrate.py")
        space = {}
        with open(path) as script:
            exec(compile(script.read(), path, "exec"), space)  # noqa: S102
        space["migrate"](self.env.cr, "19.0.1.5.1")
        self.assertFalse(order.pan_timer_running)


# After every module: these load after this one.
@tagged("post_install", "-at_install")
class TestOtherApps(ClockCase):
    def test_a_ticket_the_technician_may_not_see(self):
        there = "ticket_id" in self.env["fsm.order"]._fields
        _logger.info("pan_field_service branch: tickets %s", "on" if there else "off")
        if not there:
            return
        ticket = self.env["helpdesk.ticket"].create(
            {"name": "Pump leaks", "description": "<p>Water</p>"}
        )
        order = self.order(person=self.tech, ticket_id=ticket.id)
        self.env.invalidate_all()
        mine = self.as_tech(order)
        mine.write({"signature": PNG, "signed_by": "Ada"})
        mine.pan_action_finish()
        self.assertTrue(order.is_closed)
        order = self.order(person=self.tech, ticket_id=ticket.id)
        self.env.invalidate_all()
        order.with_user(self.planner).pan_action_complete()
        self.assertTrue(order.is_closed)
        # Who does the tickets is still asked about this one.
        order = self.order(person=self.tech, ticket_id=ticket.id)
        self.planner.group_ids |= self.env.ref("helpdesk_mgmt.group_helpdesk_user")
        self.env.invalidate_all()
        asked = order.with_user(self.planner).pan_action_complete()
        self.assertEqual(asked["res_model"], "fsm.order.close.wizard")

    def test_complete_on_the_form(self):
        arch = (
            self.env["fsm.order"]
            .with_user(self.planner)
            .get_view(self.env.ref("fieldservice.fsm_order_form").id)["arch"]
        )
        names = etree.fromstring(arch).xpath("//header//button/@name")
        self.assertIn("pan_action_complete", names)
        self.assertNotIn("action_complete", names)

    def test_sold_at_a_fixed_price(self):
        there = "sale_line_id" in self.env["fsm.order"]._fields
        _logger.info("pan_field_service branch: sold %s", "on" if there else "off")
        if not there:
            return
        product = self.env["product.product"].create(
            {"name": "Yearly service", "type": "service", "list_price": 250}
        )
        pump = self.env["product.product"].create({"name": "Pump", "type": "consu"})
        sale = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "order_line": [(0, 0, {"product_id": product.id})],
            }
        )
        sale.action_confirm()
        order = self.order(person=self.tech, pan_duration=2)
        order.pan_duration = 2
        order.action_complete()
        self.assertEqual(order._pan_hours_to_invoice(), 2)
        order.sale_line_id = sale.order_line
        self.assertEqual(order._pan_hours_to_invoice(), 0)
        order.invalidate_recordset()
        self.assertFalse(order.pan_to_invoice)
        self.assertNotIn(
            order, self.env["fsm.order"].search([("pan_to_invoice", "=", True)])
        )
        self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": pump.id}
        )
        self.assertTrue(order._pan_materials_to_invoice())
        sale._action_cancel()
        self.assertEqual(order._pan_hours_to_invoice(), 2)
