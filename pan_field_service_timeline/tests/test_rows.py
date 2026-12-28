# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields
from odoo.tests import tagged

from .common import START, STOP, TimelineCase

DAY = {
    "start": "2026-12-09 23:00:00",
    "stop": "2026-12-10 23:00:00",
    "first_day": "2026-12-10",
    "last_day": "2026-12-10",
}


@tagged("post_install", "-at_install")
class TestRows(TimelineCase):
    """Who has a row, when they work, and how much is planned."""

    def ids(self, data):
        return [row["id"] for row in data["rows"]]

    def closed(self, data, person):
        return [
            (*map(fields.Datetime.to_string, part[:2]), part[2])
            for part in data["info"][person.id]["unavailable"]
        ]

    def test_cancelled_is_told_apart(self):
        order = self.plan(self.tech)
        order.action_cancel()
        [record] = [r for r in self.load()["records"] if r["id"] == order.id]
        self.assertTrue(record["pan_is_cancelled"])

    def test_everybody_has_a_row(self):
        gone = self.env["fsm.person"].create({"name": "Gone"})
        order = self.plan(gone)
        gone.active = False
        data = self.load()
        self.assertEqual(data["rows"][0], {"id": False, "name": "Unassigned"})
        self.assertLessEqual({self.tech.id, self.other.id}, set(self.ids(data)))
        # Who left has none, except for the work still on their name.
        self.assertNotIn(gone.id, self.ids(data))
        [record] = [r for r in data["records"] if r["id"] == order.id]
        self.assertEqual(record["pan_worker_ids"], gone.ids)
        self.assertEqual(data["names"]["pan_worker_ids"][gone.id], "Gone")

    def test_a_search_for_a_worker(self):
        for condition in (
            ("person_id", "=", self.tech.id),
            ("person_id", "ilike", "tess"),
            ("person_ids", "in", self.tech.ids),
        ):
            data = self.load(domain=[condition])
            self.assertEqual(self.ids(data), self.tech.ids, condition)
        self.assertEqual(
            self.ids(self.load(domain=[("person_id", "=", False)])), [False]
        )
        others = self.load(domain=[("pan_title", "ilike", "boiler")])
        self.assertIn(self.other.id, self.ids(others))

    def test_by_the_calendar_of_the_company(self):
        data = self.load()
        # Saturday and Sunday.
        weekend = ("2026-12-11 23:00:00", "2026-12-13 23:00:00", False)
        self.assertEqual(self.closed(data, self.tech), [weekend])
        self.assertEqual(data["info"][self.tech.id]["capacity"], 40)
        # Of one day the hours nobody works, and the break.
        closed = self.closed(self.load(period=DAY), self.tech)
        self.assertEqual(
            closed,
            [
                ("2026-12-09 23:00:00", "2026-12-10 07:00:00", False),
                ("2026-12-10 11:00:00", "2026-12-10 12:00:00", False),
                ("2026-12-10 16:00:00", "2026-12-10 23:00:00", False),
            ],
        )

    def test_by_the_calendar_of_the_worker(self):
        mornings = self.calendar.copy({"name": "Mornings"})
        mornings.attendance_ids.filtered(lambda a: a.day_period != "morning").unlink()
        self.tech.calendar_id = mornings
        self.day_off("Free", "2026-12-09", calendar_id=mornings.id)
        data = self.load()
        self.assertEqual(data["info"][self.tech.id]["capacity"], 16)
        self.assertEqual(data["info"][self.other.id]["capacity"], 40)
        self.assertIn("Free", [part[2] for part in self.closed(data, self.tech)])

    def test_a_closing_day(self):
        self.day_off("Winter closing", "2026-12-09")
        data = self.load()
        closed = ("2026-12-08 23:00:00", "2026-12-09 23:00:00", "Winter closing")
        self.assertIn(closed, self.closed(data, self.tech))
        self.assertEqual(data["info"][self.tech.id]["capacity"], 32)

    def test_a_day_off_says_no_reason(self):
        resource = self.env["resource.resource"].create(
            {
                "name": "Tess",
                "user_id": self.tech_user.id,
                "calendar_id": self.calendar.id,
                "tz": "Europe/Amsterdam",
            }
        )
        self.day_off("Surgery", "2026-12-09", resource_id=resource.id)
        data = self.load()
        self.assertEqual(data["info"][self.tech.id]["capacity"], 32)
        self.assertEqual(data["info"][self.other.id]["capacity"], 40)
        self.assertNotIn("Surgery", str(data))

    def test_an_employee_without_a_login(self):
        if "hr.employee" not in self.env:
            self.skipTest("hr is not installed")
        person = self.env["fsm.person"].create({"name": "Nora"})
        half = self.calendar.copy({"name": "Half"})
        half.attendance_ids.filtered(lambda a: int(a.dayofweek) > 1).unlink()
        self.env["hr.employee"].create(
            {
                "name": "Nora",
                "work_contact_id": person.partner_id.id,
                "resource_calendar_id": half.id,
            }
        )
        self.assertEqual(self.load()["info"][person.id]["capacity"], 16)

    def test_planned_hours(self):
        """Without the break, and of several days without the nights."""
        day = self.plan(self.tech, "2026-12-07 07:00:00", 9)
        short = self.plan(self.tech, "2026-12-08 08:00:00", 2)
        days = self.plan(self.other, "2026-12-07 07:00:00", 57)
        evening = self.plan(self.other, "2026-12-10 18:00:00", 2)
        cancelled = self.plan(self.other, "2026-12-11 08:00:00", 2)
        cancelled.sudo().stage_id = self.env.ref("fieldservice.fsm_stage_cancelled")
        hours = {r["id"]: r["pan_planned_hours"] for r in self.load()["records"]}
        self.assertEqual(
            [hours[o.id] for o in (day, short, days, evening, cancelled)],
            [8, 2, 24, 2, 0],
        )

    def test_several_workers_and_days(self):
        """On the row of everybody, in every week it touches."""
        both = (self.tech | self.other).ids
        order = self.plan(
            self.tech, "2026-12-04 08:00:00", 80, person_ids=[(6, 0, both)]
        )
        [record] = [r for r in self.load()["records"] if r["id"] == order.id]
        self.assertCountEqual(record["pan_worker_ids"], both)

    def test_grouped_by_the_lead(self):
        data = self.load(group_by="person_id")
        self.assertIn(self.tech.id, self.ids(data))
        self.assertEqual(data["info"][self.tech.id]["capacity"], 40)
        self.assertIsNone(self.load(group_by="pan_customer_id")["rows"])

    def test_the_views_load(self):
        for name in (
            "fieldservice.action_fsm_operation_order",
            "fieldservice.action_fsm_dash_order",
            "pan_field_service.action_my_work_window",
        ):
            modes = [mode for __, mode in self.env.ref(name).views]
            self.assertIn("pan_map", modes, name)
            modes.remove("pan_map")
            self.assertEqual(modes[-1], "pan_gantt", name)
            self.assertIn(modes[0], ("list", "kanban"), name)
        planning = self.env.ref("pan_field_service_timeline.action_planning")
        self.assertEqual(planning.views[0][1], "pan_gantt")
        for name in (START, STOP):
            self.assertIn(
                name, self.env["fsm.order"].get_view(False, "pan_gantt")["arch"]
            )
