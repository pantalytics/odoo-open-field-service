# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
from datetime import datetime
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo.exceptions import UserError
from odoo.tests import new_test_user
from odoo.tools import mute_logger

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

    def test_planning_is_not_the_actual_start(self):
        """OCA's form copies the planned start into the actual one."""
        order = self.order(person=self.tech)
        order.date_start = order.scheduled_date_start
        with self.at("2026-12-10 08:40:00"):
            self.as_tech(order).pan_action_start()
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8, 40))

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

    def test_time_goes_to_the_project_of_the_order(self):
        """OCA fieldservice_project gives an order a project. One that takes no
        timesheets does not keep the technician from pressing Stop."""
        if not self.timesheets or "project_id" not in self.env["fsm.order"]._fields:
            return
        projects = self.env["project.project"].create(
            [
                {"name": "Visits", "allow_timesheets": True},
                {"name": "No hours", "allow_timesheets": False},
            ]
        )
        self.assertTrue(projects[0].account_id)
        for project, booked_on in zip(projects, ("Visits", "Field Service")):
            order = self.as_tech(self.order(person=self.tech, project_id=project.id))
            with self.at("2026-12-10 08:00:00"):
                order.pan_action_start()
            with self.at("2026-12-10 09:00:00"):
                order.pan_action_stop()
            self.assertEqual(order.sudo().pan_timesheet_ids.project_id.name, booked_on)

    def test_one_order_at_a_time(self):
        first = self.as_tech(self.order(person=self.tech, pan_title="Boiler"))
        second = self.as_tech(self.order(person=self.tech))
        first.pan_action_start()
        with self.assertRaisesRegex(UserError, "still working on .* Boiler"):
            second.pan_action_start()
        first.pan_action_stop()
        second.pan_action_start()
        self.assertTrue(second.pan_timer_running)

    def test_two_starts_at_the_same_moment(self):
        """Neither sees the other's clock: the database refuses the second."""
        first, second = self.order(person=self.tech), self.order(person=self.tech)
        self.as_tech(first).pan_action_start()
        with (
            patch.object(type(second), "_pan_check_can_start", return_value=None),
            mute_logger("odoo.sql_db"),
            self.assertRaises(IntegrityError),
        ):
            self.as_tech(second).pan_action_start()
            self.env.flush_all()

    def test_an_order_given_to_somebody_else_stops_the_clock(self):
        planner = new_test_user(
            self.env, login="planner", groups="fieldservice.group_fsm_dispatcher"
        )
        order = self.order(person=self.tech)
        with self.at("2026-12-10 08:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 08:30:00"):
            order.with_user(planner).person_ids = self.other  # one more
            self.assertTrue(order.pan_timer_running)
        with self.at("2026-12-10 09:00:00"):
            order.with_user(planner).person_id = self.other
        self.assertFalse(order.pan_timer_running)
        self.assertAlmostEqual(order.pan_duration, 1.0)
        if self.timesheets:
            self.assertEqual(order.pan_timesheet_ids.employee_id, self.employee)
        # The first technician goes on with the next one.
        self.as_tech(self.order(person=self.tech)).pan_action_start()

    def test_uninstall_leaves_the_hours(self):
        """An xml id of this module on the project would delete it, and the
        hours on it, with the module."""
        if not self.timesheets:
            return
        order = self.as_tech(self.order(person=self.tech))
        order.pan_action_start()
        order.pan_action_stop()
        project = order.sudo().pan_timesheet_ids.project_id
        xmlids = project.get_external_id()[project.id]
        self.assertFalse(xmlids.startswith("pan_field_service."), xmlids)

    def test_employee_unlinked_while_working_does_not_block_stop(self):
        if not self.timesheets:
            return
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        self.employee.user_id = False
        with self.at("2026-12-10 09:00:00"):
            order.pan_action_stop()
        self.assertAlmostEqual(order.pan_duration, 1.0)
        self.assertFalse(order.sudo().pan_timesheet_ids)
        self.assertIn("No timesheet line", order.message_ids[:1].body)

    def test_start_without_an_employee_says_why(self):
        if not self.timesheets:
            # Without timesheets there is nothing to refuse: Stop just works.
            order = self.as_tech(self.order(person=self.other))
            order = order.with_user(self.other_user)
            order.pan_action_start()
            order.pan_action_stop()
            self.assertFalse(order.pan_timer_running)
            return
        order = self.order(person=self.other).with_user(self.other_user)
        with self.assertRaisesRegex(UserError, "not linked to an employee"):
            order.pan_action_start()
        self.assertFalse(order.pan_timer_running)

    def test_timesheets_switch_is_the_module(self):
        order = self.order(person=self.tech)
        with patch.object(type(order), "_pan_timesheets_enabled", return_value=False):
            with self.at("2026-12-10 08:00:00"):
                self.as_tech(order).pan_action_start()
            with self.at("2026-12-10 09:00:00"):
                self.as_tech(order).pan_action_stop()
        self.assertFalse(order.pan_timesheet_ids)
