# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import TimelineCase


@tagged("post_install", "-at_install")
class TestWarnings(TimelineCase):
    """The timeline warns of what the form warns of, for all orders at once."""

    def marks(self, *orders):
        orders = self.env["fsm.order"].union(*(order.sudo() for order in orders))
        orders.invalidate_recordset()
        shown = [order.pan_timeline_warning or "" for order in orders]
        for order in orders:
            said = order.pan_plan_warning or ""
            here = order.pan_timeline_warning or ""
            self.assertEqual("also planned" in said, "Double booked" in here)
            self.assertEqual(" off" in said, "Day off" in here)
        return shown

    def test_double_booked(self):
        first = self.plan(self.tech, "2026-12-10 08:00:00", 2)
        after = self.plan(self.tech, "2026-12-10 10:00:00", 2)
        self.assertEqual(self.marks(first, after), ["", ""])
        along = self.plan(
            self.other, "2026-12-10 09:00:00", 0.5, person_ids=[(6, 0, self.tech.ids)]
        )
        self.assertEqual(
            self.marks(first, after, along), ["Double booked", "", "Double booked"]
        )

    def test_under_a_long_one(self):
        """Not only the order next to it."""
        long = self.plan(self.tech, "2026-12-07 08:00:00", 72)
        inside = [self.plan(self.tech, f"2026-12-0{day} 08:00:00", 1) for day in (8, 9)]
        self.assertEqual(self.marks(long, *inside), ["Double booked"] * 3)

    def test_the_same_start_without_a_length(self):
        orders = [self.plan(self.tech, "2026-12-10 08:00:00", 0) for __ in range(2)]
        apart = self.plan(self.tech, "2026-12-10 09:00:00", 0)
        self.assertEqual(self.marks(*orders, apart), ["Double booked"] * 2 + [""])

    def test_not_of_a_closed_one(self):
        first, second = (self.plan(self.tech) for __ in range(2))
        second.sudo().stage_id = self.env.ref("fieldservice.fsm_stage_cancelled")
        self.assertEqual(self.marks(first, second), ["", ""])

    def test_a_day_off(self):
        resource = self.env["resource.resource"].create(
            {
                "name": "Tess",
                "user_id": self.tech_user.id,
                "calendar_id": self.calendar.id,
            }
        )
        self.day_off("Surgery", "2026-12-10", resource_id=resource.id)
        off, fine = self.plan(self.tech), self.plan(self.other)
        self.assertEqual(self.marks(off, fine), ["Day off", ""])

    def test_a_holiday_that_is_allowed(self):
        self.company.fsm_order_allow_schedule_on_leave = True
        self.day_off("Winter closing", "2026-12-10")
        mornings = self.calendar.copy({"name": "Mornings"})
        self.day_off("Free", "2026-12-11", calendar_id=mornings.id)
        self.other.calendar_id = mornings
        orders = [
            self.plan(self.tech),
            self.plan(self.tech, "2026-12-11 08:00:00"),
            self.plan(self.other, "2026-12-11 08:00:00"),
            self.plan(None, "2026-12-10 08:00:00"),
        ]
        shown = self.marks(*orders[:3])
        self.assertEqual(shown, ["Day off", "", "Day off"])

    def test_late_and_running(self):
        self.make_employees()
        with self.at("2026-12-10 11:00:00"):
            late, running, coming = (
                self.plan(person, start)
                for person, start in (
                    (self.other, "2026-12-10 08:00:00"),
                    (self.tech, "2026-12-10 08:00:00"),
                    (self.tech, "2026-12-10 12:00:00"),
                )
            )
            self.as_tech(running.sudo(False)).pan_action_start()
            shown = {
                r["id"]: (r["pan_timeline_late"], r["pan_timer_running"])
                for r in self.load()["records"]
            }
        self.assertEqual(
            [shown[order.id] for order in (late, running, coming)],
            [(True, False), (False, True), (False, False)],
        )

    def test_a_month_is_a_few_queries(self):
        """As many for forty orders as for four."""

        def count(orders):
            orders.sudo().invalidate_recordset()
            self.env.invalidate_all()
            start = self.env.cr.sql_log_count
            self.load(domain=[("id", "in", orders.ids)])
            return self.env.cr.sql_log_count - start

        people = [self.tech, self.other]
        orders = self.env["fsm.order"].union(
            *(
                self.plan(people[n % 2], f"2026-12-{7 + n % 5:02} {7 + n % 9:02}:00:00")
                for n in range(40)
            )
        )
        count(orders)
        self.assertLessEqual(count(orders), count(orders[:4]) + 3)
