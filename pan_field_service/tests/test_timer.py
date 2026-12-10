# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError

from .common import FieldServiceCase

_logger = logging.getLogger(__name__)


class TestTimer(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.timesheets = "project_id" in cls.env["account.analytic.line"]._fields
        if cls.timesheets:
            cls.employee = cls.env["hr.employee"].create(
                {"name": "Tess Technician", "user_id": cls.tech_user.id}
            )

    def test_start_and_stop_record_the_time(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:05:00"):
            order.pan_action_start()
        self.assertTrue(order.pan_timer_running)
        self.assertEqual(order.pan_started_at, datetime(2026, 12, 10, 8, 5))
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8, 5))
        self.assertEqual(
            order.stage_id, self.env.ref("pan_field_service.fsm_stage_in_progress")
        )
        with self.at("2026-12-10 09:35:00"):
            order.pan_action_stop()
        self.assertFalse(order.pan_timer_running)
        self.assertEqual(order.pan_stopped_at, datetime(2026, 12, 10, 9, 35))
        self.assertEqual(order.date_end, datetime(2026, 12, 10, 9, 35))
        self.assertAlmostEqual(order.pan_duration, 1.5)
        self.assertAlmostEqual(order.duration, 1.5)  # OCA's actual duration

    def test_a_break_does_not_count(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        with self.at("2026-12-10 10:00:00"):
            order.pan_action_stop()
        with self.at("2026-12-10 10:30:00"):
            order.pan_action_start()
        with self.at("2026-12-10 11:15:00"):
            order.pan_action_stop()
        self.assertAlmostEqual(order.pan_duration, 2.75)
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8, 0))
        self.assertEqual(order.date_end, datetime(2026, 12, 10, 11, 15))

    def test_refusals(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.assertRaises(UserError):
            order.pan_action_stop()
        order.pan_action_start()
        with self.assertRaises(UserError):
            order.pan_action_start()
        closed = self.order(person=self.tech)
        closed.action_cancel()
        with self.assertRaises(UserError):
            self.as_tech(closed).pan_action_start()

    def test_stop_and_the_timesheet(self):
        """A timesheet line with hr_timesheet; none without. CI runs both."""
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        with self.at("2026-12-10 10:30:00"):
            order.pan_action_stop()
        _logger.info(
            "pan_field_service branch: timesheets %s",
            "on" if self.timesheets else "off",
        )
        if not self.timesheets:
            self.assertFalse(order._pan_timesheets_enabled())
            self.assertFalse(order.sudo().pan_timesheet_ids)
            return
        line = order.sudo().pan_timesheet_ids
        self.assertEqual(len(line), 1)
        self.assertAlmostEqual(line.unit_amount, 2.5)
        self.assertEqual(line.employee_id, self.employee)
        self.assertEqual(str(line.date), "2026-12-10")
        self.assertEqual(line.project_id.name, "Field Service")
        self.assertIn(order.name, line.name)
        # The next order books on the same project.
        second = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 11:00:00"):
            second.pan_action_start()
        with self.at("2026-12-10 11:30:00"):
            second.pan_action_stop()
        self.assertEqual(second.sudo().pan_timesheet_ids.project_id, line.project_id)

    def test_stop_without_an_employee_says_why(self):
        if not self.timesheets:
            # Without timesheets there is nothing to refuse: Stop just works.
            order = self.as_tech(self.order(person=self.other))
            order = order.with_user(self.other_user)
            order.pan_action_start()
            order.pan_action_stop()
            self.assertFalse(order.pan_timer_running)
            return
        order = self.order(person=self.other).with_user(self.other_user)
        order.pan_action_start()
        with self.assertRaisesRegex(UserError, "not linked to an employee"):
            order.pan_action_stop()

    def test_timesheets_switch_is_the_module(self):
        order = self.order(person=self.tech)
        with patch.object(type(order), "_pan_timesheets_enabled", return_value=False):
            with self.at("2026-12-10 08:00:00"):
                self.as_tech(order).pan_action_start()
            with self.at("2026-12-10 09:00:00"):
                self.as_tech(order).pan_action_stop()
        self.assertFalse(order.pan_timesheet_ids)
