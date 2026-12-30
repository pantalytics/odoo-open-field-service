# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, new_test_user

from .common import PNG, FieldServiceCase


class ClockCase(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.timesheets = "project_id" in cls.env["account.analytic.line"]._fields
        cls.make_employees()
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia Planner",
            groups="fieldservice.group_fsm_dispatcher",
        )

    def run_clock(self, order, user, start, stop=None):
        with self.at(start):
            order.with_user(user).pan_action_start()
        if stop:
            with self.at(stop):
                return order.with_user(user).pan_action_stop()


class TestTwoPeople(ClockCase):
    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech, person_ids=[(4, self.other.id)])

    def test_each_their_own_clock(self):
        order = self.job
        self.run_clock(order, self.tech_user, "2026-12-10 08:00:00")
        self.assertFalse(order.with_user(self.other_user).pan_my_clock)
        self.run_clock(order, self.other_user, "2026-12-10 08:30:00")
        self.assertEqual(order.pan_working_names, "Tess Technician, Otto Other")
        with self.at("2026-12-10 09:00:00"):
            order.with_user(self.tech_user).pan_action_stop()
        self.assertTrue(order.pan_timer_running)
        self.assertEqual(order.pan_started_by_id, self.other_user)
        with self.at("2026-12-10 10:00:00"):
            order.with_user(self.other_user).pan_action_stop()
        self.assertFalse(order.pan_timer_running)
        self.assertAlmostEqual(order.pan_duration, 2.5)
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8))
        self.assertEqual(order.date_end, datetime(2026, 12, 10, 10))
        if self.timesheets:
            hours = {
                line.employee_id.name: line.unit_amount
                for line in order.pan_timesheet_ids
            }
            self.assertEqual(hours, {"Tess Technician": 1.0, "Otto Other": 1.5})

    def test_nobody_stops_a_colleague(self):
        self.run_clock(self.job, self.tech_user, "2026-12-10 08:00:00")
        said = self.job.with_user(self.other_user).pan_action_stop()
        self.assertIn("not started", said["params"]["message"])
        self.assertTrue(self.job.pan_timer_running)
        with self.at("2026-12-10 09:00:00"):  # the office can
            self.job.with_user(self.planner).pan_action_stop()
        self.assertFalse(self.job.pan_timer_running)

    def test_finish_stops_everybody(self):
        for user in (self.tech_user, self.other_user):
            self.run_clock(self.job, user, "2026-12-10 08:00:00")
        with self.at("2026-12-10 09:00:00"):
            self.job.with_user(self.tech_user).pan_action_finish_unsigned()
            self.job.with_user(self.tech_user)._pan_finish_unsigned("Nobody home")
        self.assertAlmostEqual(self.job.pan_duration, 2.0)
        self.assertFalse(self.env["pan.fsm.clock"].search([]))

    def test_signing_stops_everybody(self):
        """The customer signs for the time, so it is there before they do."""
        for sign in ("the button", "the signature"):
            order = self.order(person=self.tech, person_ids=[(4, self.other.id)])
            mine = self.as_tech(order)
            for user in (self.tech_user, self.other_user):
                self.run_clock(order, user, "2026-12-10 08:00:00")
            with self.subTest(sign=sign), self.at("2026-12-10 09:00:00"):
                if sign == "the button":
                    mine.pan_action_sign()
                    self.assertAlmostEqual(order.pan_duration, 2.0)
                mine.write({"signature": PNG, "signed_by": "Ada"})
                self.assertFalse(order.pan_timer_running or order.pan_clock_ids)
                self.assertAlmostEqual(order.pan_duration, 2.0)
                with self.assertRaisesRegex(UserError, "Remove the signature"):
                    order.with_user(self.other_user).pan_action_start()
            told = self.env["mail.message"].search(
                [("res_id", "=", order.id), ("body", "ilike", "lets the customer sign")]
            )
            self.assertEqual(told.partner_ids, self.other_user.partner_id)
            with self.at("2026-12-10 11:00:00"):
                mine.pan_action_finish()
            self.assertAlmostEqual(order.pan_duration, 2.0)

    def test_one_is_taken_off(self):
        for user in (self.tech_user, self.other_user):
            self.run_clock(self.job, user, "2026-12-10 08:00:00")
        with self.at("2026-12-10 09:00:00"):
            self.job.with_user(self.planner).person_ids = [(5,)]
        self.assertEqual(self.job.pan_clock_ids.user_id, self.tech_user)
        self.assertAlmostEqual(self.job.pan_duration, 1.0)

    def test_who_loses_the_order_hears_it(self):
        self.run_clock(self.job, self.tech_user, "2026-12-10 08:00:00")
        with self.at("2026-12-10 09:00:00"):
            self.job.with_user(self.planner).action_cancel()
        told = self.env["mail.message"].search(
            [("res_id", "=", self.job.id), ("message_type", "=", "user_notification")]
        )
        self.assertEqual(told.partner_ids, self.tech_user.partner_id)
        self.assertIn("Pia Planner", told.body)
        said = self.job.with_user(self.tech_user).pan_action_stop()
        self.assertIn("was closed", said["params"]["message"])


class TestForgottenClock(ClockCase):
    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)

    def answer(self, action, stopped_at):
        wizard = self.env["pan.fsm.finish"].with_user(self.tech_user)
        wizard = wizard.browse(action["res_id"])
        self.assertTrue(wizard.ask_stop)
        with Form(wizard) as form:
            form.stopped_at = stopped_at
        return wizard.action_confirm()

    def test_it_asks_when_the_work_ended(self):
        action = self.run_clock(
            self.job, self.tech_user, "2026-12-10 13:00:00", "2026-12-11 07:00:00"
        )
        self.assertEqual(action["res_model"], "pan.fsm.finish")
        self.assertTrue(self.job.pan_timer_running)
        with self.at("2026-12-11 07:00:00"):
            for wrong in ("2026-12-10 12:00:00", "2026-12-11 08:00:00"):
                with self.assertRaisesRegex(UserError, "not in the future"):
                    self.answer(action, wrong)
            self.answer(action, "2026-12-10 16:00:00")
        self.assertFalse(self.job.pan_timer_running)
        self.assertAlmostEqual(self.job.pan_duration, 3.0)
        self.assertEqual(self.job.date_end, datetime(2026, 12, 10, 16))
        if self.timesheets:
            self.assertEqual(str(self.job.pan_timesheet_ids.date), "2026-12-10")

    def test_finish_asks_too(self):
        """Before the customer signs, and at Finish without a signature."""
        mine = self.as_tech(self.job)
        self.run_clock(self.job, self.tech_user, "2026-12-10 13:00:00")
        with self.at("2026-12-11 07:00:00"):
            with self.assertRaisesRegex(UserError, "Press Stop"):
                mine.write({"signature": PNG, "signed_by": "Ada"})
            self.assertFalse(self.job.signature)
            self.answer(mine.pan_action_sign(), "2026-12-10 14:00:00")
            self.assertFalse(self.job.pan_timer_running)
            self.assertAlmostEqual(self.job.pan_duration, 1.0)
            mine.write({"signature": PNG, "signed_by": "Ada"})
            mine.pan_action_finish()
        self.assertTrue(self.job.is_closed)
        self.assertAlmostEqual(self.job.pan_duration, 1.0)
        other = self.order(person=self.tech)
        self.run_clock(other, self.tech_user, "2026-12-10 13:00:00")
        with self.at("2026-12-11 07:00:00"):
            action = self.as_tech(other).pan_action_finish_unsigned()
            wizard = self.env["pan.fsm.finish"].with_user(self.tech_user)
            wizard = wizard.browse(action["res_id"])
            wizard.write({"stopped_at": "2026-12-10 15:00:00", "reason": "Closed"})
            wizard.action_confirm()
        self.assertTrue(other.is_closed)
        self.assertAlmostEqual(other.pan_duration, 2.0)

    def test_closed_by_the_office_it_bills_no_week(self):
        self.run_clock(self.job, self.tech_user, "2026-12-10 08:00:00")
        with self.at("2026-12-17 08:00:00"):
            self.job.with_user(self.planner).action_complete()
        self.assertFalse(self.job.pan_timer_running)
        self.assertFalse(self.job.pan_duration or self.job.pan_timesheet_ids)
        notes = " ".join(self.job.message_ids.mapped("body"))
        self.assertIn("forgot to press Stop", notes)
        no_time = self.env["fsm.order"].search([("pan_duration", "=", 0)])
        self.assertIn(self.job, no_time)

    def test_a_long_day_and_an_evening_are_not_asked(self):
        self.run_clock(
            self.job, self.tech_user, "2026-12-10 06:00:00", "2026-12-10 17:00:00"
        )
        self.assertAlmostEqual(self.job.pan_duration, 11.0)
        self.run_clock(  # 22:00 to 03:00 in Amsterdam
            self.job, self.tech_user, "2026-12-10 21:00:00", "2026-12-11 02:00:00"
        )
        self.assertAlmostEqual(self.job.pan_duration, 16.0)
        if self.timesheets:
            days = {str(day) for day in self.job.pan_timesheet_ids.mapped("date")}
            self.assertEqual(days, {"2026-12-10"})

    def test_twelve_hours_of_one_day(self):
        """06:00 to 18:30 in Amsterdam: no night in it, and still too long."""
        order = self.order(person=self.tech)
        self.run_clock(order, self.tech_user, "2026-12-10 05:00:00")
        with self.at("2026-12-10 17:00:00"):
            self.assertFalse(order.sudo().pan_clock_ids._pan_is_forgotten())
        with self.at("2026-12-10 17:01:00"):
            asked = self.as_tech(order).pan_action_stop()
        self.assertEqual(asked["res_model"], "pan.fsm.finish")
        self.assertTrue(order.pan_timer_running)

    def test_the_night_the_clock_goes_back(self):
        """25 October 2026, 03:00 becomes 02:00: three hours were worked."""
        self.run_clock(
            self.job, self.tech_user, "2026-10-24 23:30:00", "2026-10-25 02:30:00"
        )
        self.assertAlmostEqual(self.job.pan_duration, 3.0)

    def test_the_dialog_is_for_ones_own_order(self):
        """Not a way to stop or finish somebody else's."""
        theirs = self.order(person=self.other)
        self.run_clock(theirs, self.other_user, "2026-12-10 08:00:00")
        wizard = self.env["pan.fsm.finish"].with_user(self.tech_user)
        vals = {"finish": True, "unsigned": True, "reason": "x"}
        with self.assertRaises(AccessError):
            wizard.create({"order_id": theirs.id, **vals})
        # It was mine when it asked.
        asked = wizard.create({"order_id": self.order(person=self.tech).id, **vals})
        asked.sudo().order_id = theirs
        with self.assertRaises(AccessError):
            asked.action_confirm()
        self.assertFalse(theirs.is_closed)


class TestWithoutSignature(ClockCase):
    def test_say_why(self):
        order = self.order(person=self.tech).with_user(self.tech_user)
        action = order.pan_action_finish_unsigned()
        wizard = self.env[action["res_model"]].with_user(self.tech_user)
        wizard = wizard.browse(action["res_id"])
        wizard.reason = "  "
        with self.assertRaisesRegex(UserError, "why"):
            wizard.action_confirm()
        self.assertFalse(order.is_closed)
        wizard.reason = "Nobody home"
        wizard.action_confirm()
        self.assertTrue(order.is_closed)
        message = order.message_ids.filtered("attachment_ids")[:1]
        self.assertNotIn("signed", message.body)
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        self.assertIn("Nobody home", html.decode())

    def test_signed_at_the_moment_of_signing(self):
        order = self.order(person=self.tech).with_user(self.tech_user)
        with self.at("2026-12-10 09:00:00"):
            order.write({"signature": PNG, "signed_by": "Ada"})
        with self.at("2026-12-10 11:00:00"):
            order.pan_action_finish()
        self.assertEqual(order.signed_on, datetime(2026, 12, 10, 9))

    def test_what_is_signed_stays(self):
        order = self.order(person=self.tech).with_user(self.tech_user)
        order.pan_photo_ids = [(0, 0, {"name": "Before", "image_1920": PNG})]
        order.write({"signature": PNG, "signed_by": "Ada"})
        order.pan_action_finish()
        with self.assertRaisesRegex(UserError, "signed"):
            order.resolution = "<p>And something else.</p>"
        with self.assertRaisesRegex(UserError, "signed"):
            order.pan_photo_ids.unlink()
        order.with_user(self.planner).resolution = "<p>Corrected.</p>"

    def test_notes_after_a_cancel_are_kept(self):
        """The office cancels while the technician still types."""
        order = self.order(person=self.tech).with_user(self.tech_user)
        order.with_user(self.planner).action_cancel()
        order.resolution = "<p>Was there already, nobody home.</p>"
        self.assertIn("nobody home", order.resolution)
