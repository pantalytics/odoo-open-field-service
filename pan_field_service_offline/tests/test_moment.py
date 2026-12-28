# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from ..models.pressed import KEY, real_moment
from .common import OfflineCase, Phone, ms


@tagged("post_install", "-at_install")
class TestMoment(OfflineCase):
    """When it was pressed counts, as far as that can be right."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.second = self.order(person=self.tech)

    def test_the_clock_of_the_phone(self):
        now = self.clock(12)
        right = real_moment(ms(self.clock(9)), ms(now), now)
        self.assertEqual(right, self.clock(9))
        # An hour ahead, as it was then.
        ahead = real_moment(ms(self.clock(10)), ms(self.clock(13)), now)
        self.assertEqual(ahead, self.clock(9))
        # Set back in between: it was pressed after it was sent.
        self.assertIsNone(real_moment(ms(self.clock(13)), ms(self.clock(11)), now))
        old = now - timedelta(days=31)
        self.assertIsNone(real_moment(ms(old), ms(now), now))
        # Never in the future.
        soon = self.clock(12, 1)
        self.assertEqual(real_moment(ms(soon), ms(soon), now), now)

    def test_nobody_chooses_a_moment_from_outside(self):
        with self.at("2026-12-10 12:00:00"):
            for moment in "2026-12-10 07:00:00", self.clock(7), {"moment": 1}:
                order = self.as_tech(self.job).with_context(**{KEY: moment})
                self.assertEqual(order._pan_moment(), fields.Datetime.now())

    def test_too_old(self):
        with self.at("2026-12-10 12:00:00"):
            phone = Phone(self, self.job)
            answer = phone.send("start", at=self.clock(12) - timedelta(days=40))
        self.refused(answer, "30 days")
        self.assertFalse(self.job.pan_clock_ids)

    def test_stop_before_start(self):
        phone = Phone(self, self.job)
        with self.at("2026-12-10 10:00:00"):
            self.as_tech(self.job).pan_action_start()
        with self.at("2026-12-10 12:00:00"):
            self.refused(phone.send("stop", at=self.clock(9)), "started later")
            # A minute is the clock of the phone.
            phone.does("stop", at=self.clock(9, 59))
        self.assertEqual(self.job.pan_duration, 0)

    def test_stop_without_a_clock(self):
        self.refused(Phone(self, self.job).send("stop"), ".")

    def test_a_clock_that_runs_already(self):
        """Started on the phone, and later on another one that did send it."""
        phone = Phone(self, self.job)
        with self.at("2026-12-10 10:00:00"):
            self.as_tech(self.second).pan_action_start()
        with self.at("2026-12-10 12:00:00"):
            answer = phone.send("start", at=self.clock(9))
        self.refused(answer, "still working")
        self.assertEqual(self.second.pan_clock_ids.started_at, self.clock(10))
        phone = Phone(self, self.second)
        with self.at("2026-12-10 12:00:00"):
            answer = phone.send("start", at=self.clock(9))
        self.refused(answer, "already")

    def test_the_same_hours_twice(self):
        phone = Phone(self, self.job)
        with self.at("2026-12-10 09:00:00"):
            self.as_tech(self.second).pan_action_start()
        with self.at("2026-12-10 11:00:00"):
            self.as_tech(self.second).pan_action_stop()
        with self.at("2026-12-10 12:00:00"):
            self.refused(phone.send("start", at=self.clock(10)), "worked on")
            phone.does("start", at=self.clock(8))
            self.refused(phone.send("stop", at=self.clock(11, 30)), "worked on")
            phone.does("stop", at=self.clock(9))
        self.assertAlmostEqual(self.job.pan_duration, 1)
        self.assertAlmostEqual(self.second.pan_duration, 2)

    def test_one_after_the_other(self):
        """Stop here and Start there, a moment apart, never overlap."""
        first, second = Phone(self, self.job), Phone(self, self.second)
        with self.at("2026-12-10 12:00:00"):
            first.does("start", at=self.clock(8))
            first.does("stop", at=self.clock(9))
            second.does("start", at=self.clock(8, 59, second=30))
            second.does("stop", at=self.clock(10))
        self.assertAlmostEqual(self.job.pan_duration + self.second.pan_duration, 2)

    def test_the_first_start_and_the_last_stop(self):
        """What comes in later may have been earlier."""
        self.job.person_ids = self.tech | self.other
        late = Phone(self, self.job)
        with self.at("2026-12-10 10:00:00"):
            self.job.with_user(self.other_user).pan_action_start()
        with self.at("2026-12-10 11:00:00"):
            self.job.with_user(self.other_user).pan_action_stop()
        with self.at("2026-12-10 12:00:00"):
            late.does("start", at=self.clock(8))
            late.does("stop", at=self.clock(9))
        self.assertEqual(self.job.date_start, self.clock(8))
        self.assertEqual(self.job.pan_stopped_at, self.clock(11))
        self.assertEqual(self.job.date_end, self.clock(11))
        self.assertAlmostEqual(self.job.pan_duration, 2)

    def test_forgotten(self):
        phone = Phone(self, self.job)
        with self.at("2026-12-10 08:00:00"):
            phone.does("start")
        with self.at("2026-12-11 08:00:00"):
            self.assertTrue(phone.send("stop").get("refused"))
            self.assertTrue(self.job.pan_clock_ids)
            stopped = ms(self.clock(10))
            phone.does("stop", stopped_at=stopped)
        self.assertAlmostEqual(self.job.pan_duration, 2)
        self.assertEqual(self.job.pan_stopped_at, self.clock(10))

    def test_when_somebody_stopped_cannot_be_anything(self):
        phone = Phone(self, self.job)
        with self.at("2026-12-10 08:00:00"):
            phone.does("start")
        for now in "2026-12-10 10:00:00", "2026-12-11 08:00:00":
            with self.at(now):
                before = ms(self.clock(7))
                after = ms(self.clock(9, day=12))
                for moment in before, after:
                    answer = phone.send("stop", stopped_at=moment)
                    self.assertTrue(answer.get("refused"), (now, moment))
        self.assertTrue(self.job.pan_clock_ids)
        self.assertEqual(self.job.pan_duration, 0)

    def test_sent_long_after_it_was_forgotten_by_nobody(self):
        """Two hours of work that come in a day later are two hours."""
        phone = Phone(self, self.job)
        with self.at("2026-12-11 12:00:00"):
            phone.does("start", at=self.clock(8))
            phone.does("stop", at=self.clock(10))
        self.assertAlmostEqual(self.job.pan_duration, 2)

    def test_signed_while_a_colleague_came_later(self):
        self.job.person_ids = self.tech | self.other
        phone = Phone(self, self.job)
        with self.at("2026-12-10 10:00:00"):
            self.job.with_user(self.other_user).pan_action_start()
        with self.at("2026-12-10 12:00:00"):
            answer = phone.send("unsigned", at=self.clock(9), reason="Away")
        self.refused(answer, "still working")
        self.assertTrue(self.job.pan_clock_ids)

    def test_the_timesheet(self):
        """The day it was, not the day it came in."""
        if not self.make_employees_there():
            return
        self.job.project_id = self.env["project.project"].create(
            {"name": "Visits", "allow_timesheets": True}
        )
        phone = Phone(self, self.job)
        with self.at("2026-12-12 12:00:00"):
            phone.does("start", at=self.clock(8))
            phone.does("stop", at=self.clock(10))
        [line] = self.job.timesheet_ids
        self.assertEqual(str(line.date), "2026-12-10")
        self.assertAlmostEqual(line.unit_amount, 2)

    def make_employees_there(self):
        return "project_id" in self.env["fsm.order"]._fields and hasattr(
            type(self.job), "timesheet_ids"
        )

    def test_old_ones_go(self):
        phone = Phone(self, self.job)
        with self.at("2026-12-10 12:00:00"):
            phone.does("start", at=self.clock(8))
            phone.does("stop", at=self.clock(10))
        logs = self.env["pan.fsm.offline.action"], self.env["pan.fsm.offline.stretch"]
        self.env.cr.execute(
            "UPDATE pan_fsm_offline_action SET create_date = '2026-12-10 12:00:00'"
        )
        for when, left in ("2027-01-10 12:00:00", True), ("2027-04-10 12:00:00", False):
            with self.at(when):
                for log in logs:
                    log.invalidate_model()
                    log._gc_old()
                    self.assertEqual(bool(log.search([])), left)
