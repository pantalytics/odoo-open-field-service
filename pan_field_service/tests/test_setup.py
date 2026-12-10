# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError

from .common import FieldServiceCase


class TestSetup(FieldServiceCase):
    def test_stages_in_order(self):
        stages = self.env["fsm.stage"].search(
            [("stage_type", "=", "order")], order="sequence"
        )
        self.assertEqual(
            stages.mapped("name"),
            ["New", "Scheduled", "In progress", "Done", "Cancelled"],
        )
        done = self.env.ref("fieldservice.fsm_stage_completed")
        self.assertTrue(done.is_closed)
        self.assertTrue(done.is_invoiceable)
        self.assertTrue(self.env.ref("fieldservice.fsm_stage_cancelled").is_closed)

    def test_default_team(self):
        team = self.env.ref("fieldservice.fsm_team_default")
        self.assertEqual(team.name, "Field Service")
        self.assertEqual(self.order().team_id, team)

    def test_order_with_a_person_and_a_time_is_scheduled(self):
        new = self.env.ref("fieldservice.fsm_stage_new")
        scheduled = self.env.ref("pan_field_service.fsm_stage_scheduled")
        self.assertEqual(self.order(start=False).stage_id, new)
        self.assertEqual(self.order(person=self.tech, start=False).stage_id, new)
        self.assertEqual(self.order(person=self.tech).stage_id, scheduled)
        later = self.order(start=False)
        later.write(
            {"person_id": self.tech.id, "scheduled_date_start": "2026-12-11 09:00:00"}
        )
        self.assertEqual(later.stage_id, scheduled)

    def test_technician_group_sees_own_orders_only(self):
        group = self.env.ref("pan_field_service.group_technician")
        self.assertIn(group, self.tech_user.group_ids)
        mine = self.order(person=self.tech)
        theirs = self.order(person=self.other)
        unassigned = self.order()
        visible = (
            self.env["fsm.order"]
            .with_user(self.tech_user)
            .search([("id", "in", (mine | theirs | unassigned).ids)])
        )
        self.assertEqual(visible, mine)
        with self.assertRaises(AccessError):
            theirs.with_user(self.tech_user).read(["name"])
        # A second worker on the order is let in too.
        theirs.person_ids = self.tech
        self.assertTrue(theirs.with_user(self.tech_user).read(["name"]))

    def test_technician_cannot_create_orders(self):
        with self.assertRaises(AccessError):
            self.env["fsm.order"].with_user(self.tech_user).create(
                {"location_id": self.location.id}
            )

    def test_customer_phone_and_route(self):
        order = self.order(person=self.tech)
        self.assertEqual(order.pan_customer_id, self.customer)
        self.assertEqual(order.pan_customer_phone, "+31 20 123 4567")
        self.assertEqual(
            order.pan_address, "Keizersgracht 1, 1015 CJ Amsterdam, Netherlands"
        )
        self.assertEqual(
            order.pan_maps_url,
            "https://www.google.com/maps/search/?api=1&query="
            "Keizersgracht+1%2C+1015+CJ+Amsterdam%2C+Netherlands",
        )
        contact = self.env["res.partner"].create(
            {"name": "Bob Onsite", "phone": "+31 6 1111 2222"}
        )
        self.location.contact_id = contact
        self.assertEqual(order.pan_customer_phone, "+31 6 1111 2222")
