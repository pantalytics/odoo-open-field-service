# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date

from .common import FieldServiceCase


class TestApprovedDay(FieldServiceCase):
    """With Open Timesheets, which is not in our CI: run with both installed."""

    def setUp(self):
        super().setUp()
        if "pan.timesheet.approval" not in self.env:
            self.skipTest("Open Timesheets is not installed")
        self.employee = self.env["hr.employee"].create(
            {"name": "Tess", "user_id": self.tech_user.id}
        )
        self.work = self.order(person=self.tech, start="2026-12-09 08:00:00")

    def run_and_approve(self, first, last):
        with self.at("2026-12-09 08:00:00"):
            self.as_tech(self.work).pan_action_start()
        self.env["pan.timesheet.approval"]._close(self.employee, first, last)
        with self.at("2026-12-09 10:00:00"):
            self.as_tech(self.work).pan_action_stop()
        self.assertFalse(self.work.pan_timer_running)
        self.assertEqual(self.work.pan_duration, 2)
        return self.work.pan_timesheet_ids

    def test_the_hours_go_to_the_nearest_open_day(self):
        line = self.run_and_approve(date(2026, 12, 9), date(2026, 12, 9))
        self.assertEqual(line.date, date(2026, 12, 8))
        self.assertEqual(line.unit_amount, 2)
        self.assertIn("approved already", self.work.message_ids[0].body)

    def test_everything_is_approved(self):
        line = self.run_and_approve(date(2026, 1, 1), date(2026, 12, 9))
        self.assertFalse(line)
        self.assertIn("are approved up to", self.work.message_ids[0].body)
