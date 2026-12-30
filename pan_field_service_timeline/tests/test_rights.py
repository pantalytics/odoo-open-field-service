# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import START, STOP, TimelineCase


@tagged("post_install", "-at_install")
class TestRights(TimelineCase):
    """The office plans; a technician looks at their own work."""

    def arch(self, user):
        Order = self.env["fsm.order"].with_user(user)
        return etree.fromstring(Order.get_view(False, "pan_gantt")["arch"])

    def test_a_technician_sees_their_own(self):
        own, other = self.plan(self.tech), self.plan(self.other)
        shared = self.plan(
            self.tech, "2026-12-11 08:00:00", person_ids=[(6, 0, self.other.ids)]
        )
        data = self.load(self.tech_user)
        shown = {record["id"] for record in data["records"]}
        self.assertLessEqual({own.id, shared.id}, shown)
        self.assertNotIn(other.id, shown)
        self.assertEqual([row["id"] for row in data["rows"]], self.tech.ids)
        # When a colleague works is not theirs to see.
        self.assertIn("capacity", data["info"][self.tech.id])
        self.assertNotIn("capacity", data["info"][self.other.id])
        self.assertNotIn("unavailable", data["info"][self.other.id])
        arch = self.arch(self.tech_user)
        self.assertEqual((arch.get("create"), arch.get("edit")), ("0", "0"))
        mobile = self.env.ref("pan_field_service.fsm_order_form_mobile")
        self.assertEqual(arch.get("form_view_id"), str(mobile.id))
        self.assertIsNone(self.arch(self.planner).get("edit"))

    def test_only_the_office_drags(self):
        order, loose = self.plan(self.tech), self.plan(self.tech, None)
        vals = {START: "2026-12-11 08:00:00", STOP: "2026-12-11 09:00:00"}
        reader = new_test_user(
            self.env, login="tl_user", groups="fieldservice.group_fsm_user"
        )
        for user in (self.tech_user, reader):
            theirs = order.with_user(user)
            with self.assertRaises(AccessError):
                theirs.pan_gantt_write(dict(vals), self.seen(order))
            with self.assertRaises(AccessError):
                loose.with_user(user).pan_gantt_plan(dict(vals), START, STOP)
        for user in (self.tech_user, reader):
            with self.assertRaises(AccessError):
                self.plan(self.other).with_user(user).pan_gantt_write({}, {})

    def test_another_company(self):
        """No orders, no workers and no rows of a company that is not chosen."""
        company = self.env["res.company"].create({"name": "Elsewhere"})
        person = self.env["fsm.person"].create(
            {"name": "Eve", "company_id": company.id}
        )
        Order = self.env["fsm.order"].with_company(company)
        order = Order.create(
            {
                "location_id": self.location.id,
                "person_id": person.id,
                "company_id": company.id,
                START: "2026-12-10 08:00:00",
                STOP: "2026-12-10 09:00:00",
            }
        )
        data = self.load()
        self.assertNotIn(order.id, [record["id"] for record in data["records"]])
        self.assertNotIn(person.id, [row["id"] for row in data["rows"]])
        with self.assertRaises(AccessError):
            order.with_user(self.planner).pan_gantt_write(
                {STOP: "2026-12-10 10:00:00"}, {}
            )
        # Both companies chosen: both are there.
        self.planner.company_ids |= company
        both = (self.company | company).ids
        Order = Order.with_user(self.planner).with_context(allowed_company_ids=both)
        data = Order.pan_gantt_load(
            [],
            ["display_name"],
            START,
            STOP,
            ["pan_worker_ids"],
            {
                "start": "2026-12-06 23:00:00",
                "stop": "2026-12-13 23:00:00",
                "first_day": "2026-12-07",
                "last_day": "2026-12-13",
            },
        )
        rows = {row["id"] for row in data["rows"]}
        self.assertLessEqual({person.id, self.tech.id}, rows)
        self.assertIn(order.id, [record["id"] for record in data["records"]])

    def test_a_worker_of_a_company_out_of_reach(self):
        """Lent out: the order is ours, and shows with their name."""
        company = self.env["res.company"].create({"name": "Elsewhere"})
        person = self.env["fsm.person"].create(
            {"name": "Eve", "company_id": company.id}
        )
        order = self.plan(person, person_ids=[(6, 0, self.tech.ids)])
        self.env.invalidate_all()
        data = self.load()
        [record] = [r for r in data["records"] if r["id"] == order.id]
        self.assertIn(person.id, record["pan_worker_ids"])
        self.assertEqual(data["names"]["pan_worker_ids"][person.id], "Eve")
        self.assertNotIn("capacity", data["info"][person.id])

    def test_a_drag_keeps_who_is_out_of_reach(self):
        company = self.env["res.company"].create({"name": "Elsewhere"})
        person = self.env["fsm.person"].create(
            {"name": "Eve", "company_id": company.id}
        )
        both = (person | self.tech).ids
        order = self.plan(self.tech, person_ids=[(6, 0, both)])
        self.env.invalidate_all()
        self.drag(order, pan_worker_ids=[[3, self.tech.id], [4, self.other.id]])
        self.env.invalidate_all()
        self.assertEqual(order.sudo().person_ids, person | self.other)

    def test_nothing_for_the_portal(self):
        self.plan(self.tech)
        portal = new_test_user(self.env, login="tl_portal", groups="base.group_portal")
        with self.assertRaises(AccessError):
            self.load(portal)
