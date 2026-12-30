# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import Form, new_test_user
from odoo.tools.safe_eval import safe_eval

from .common import FieldServiceCase


class TestPlanning(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia Planner",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )
        cls.scheduled = cls.env.ref("pan_field_service.fsm_stage_scheduled")
        cls.new = cls.env.ref("fieldservice.fsm_stage_new")

    def test_moved_it_takes_as_long(self):
        order = self.order(person=self.tech, scheduled_duration=2)
        order.scheduled_date_start = "2026-12-11 13:00:00"
        self.assertEqual(order.scheduled_date_end, datetime(2026, 12, 11, 15))
        self.assertEqual(order.scheduled_duration, 2)
        with Form(order.with_user(self.planner), "fieldservice.fsm_order_form") as form:
            form.scheduled_date_start = "2026-12-12 08:00:00"
        self.assertEqual(order.scheduled_date_end, datetime(2026, 12, 12, 10))

    def test_several_at_once(self):
        orders = self.order(scheduled_duration=2) | self.order(scheduled_duration=1)
        orders.write({"scheduled_date_start": "2026-12-14 08:00:00"})
        self.assertEqual(
            orders.mapped("scheduled_date_end"),
            [datetime(2026, 12, 14, 10), datetime(2026, 12, 14, 9)],
        )
        orders.write({"scheduled_duration": 3, "person_id": self.tech.id})
        self.assertEqual(
            set(orders.mapped("scheduled_date_end")), {datetime(2026, 12, 14, 11)}
        )
        self.assertEqual(orders.stage_id, self.scheduled)

    def test_planning_leaves_the_actual_start(self):
        order = self.order(person=self.tech, scheduled_duration=1)
        order.date_start = "2026-12-10 08:12:00"
        with Form(order, "fieldservice.fsm_order_form") as form:
            form.scheduled_date_start = "2026-12-15 08:00:00"
        self.assertEqual(order.date_start, datetime(2026, 12, 10, 8, 12))

    def test_without_a_worker_it_is_new_again(self):
        order = self.order(person=self.tech)
        self.assertEqual(order.stage_id, self.scheduled)
        order.person_id = False
        self.assertEqual(order.stage_id, self.new)
        order.person_id = self.other
        self.assertEqual(order.stage_id, self.scheduled)
        order.scheduled_date_start = False
        self.assertEqual(order.stage_id, self.new)

    def test_a_copy_is_the_next_visit(self):
        order = self.order(
            person=self.tech,
            pan_title="Yearly service",
            resolution="<p>Replaced the filter.</p>",
            date_start="2026-12-10 08:00:00",
            date_end="2026-12-10 09:00:00",
        )
        copy = order.copy()
        self.assertEqual(copy.pan_title, "Yearly service")
        self.assertFalse(copy.resolution)
        self.assertFalse(copy.date_start or copy.date_end)
        self.assertFalse(copy.scheduled_date_start or copy.scheduled_date_end)
        self.assertEqual(copy.stage_id, self.new)

    def test_double_booked(self):
        first = self.order(person=self.tech, scheduled_duration=2, pan_title="Boiler")
        after = self.order(person=self.tech, start="2026-12-10 10:00:00")
        self.assertFalse(after.pan_plan_warning)
        during = self.order(person=self.other, start="2026-12-10 09:00:00")
        self.assertFalse(during.pan_plan_warning)
        during.person_ids = self.tech
        self.assertIn("Tess Technician is also planned on", during.pan_plan_warning)
        self.assertIn("Boiler", during.pan_plan_warning)
        first.action_cancel()
        during.invalidate_recordset(["pan_plan_warning"])
        self.assertFalse(during.pan_plan_warning)

    def test_no_address(self):
        self.location.write({"street": False, "city": False})
        self.assertIn("has no address", self.order(start=False).pan_plan_warning)

    def leave(self, name, resource=None):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": name,
                "resource_id": resource.id if resource else False,
                "date_from": "2026-12-10 00:00:00",
                "date_to": "2026-12-10 22:59:59",
            }
        )

    def test_an_absent_worker(self):
        """Planning goes on, with a warning that does not say why they are off."""
        resource = self.env["resource.resource"].create(
            {"name": "Tess", "user_id": self.tech_user.id}
        )
        self.leave("Dentist", resource)
        order = self.order(person=self.tech, scheduled_duration=1)
        self.assertIn("Tess Technician is off", order.pan_plan_warning)
        self.assertNotIn("Dentist", order.pan_plan_warning)
        other = self.order(person=self.other, scheduled_duration=1)
        self.assertFalse(other.pan_plan_warning)

    def test_somebody_elses_day_off_stops_nobody(self):
        """OCA refused every plan with anybody's day off in it."""
        resource = self.env["resource.resource"].create({"name": "Somebody"})
        self.leave("Dentist", resource)
        plan = {"start": "2026-12-09 08:00:00", "scheduled_duration": 60}
        self.assertTrue(self.order(person=self.tech, **plan))
        self.leave("Company day")
        with self.assertRaisesRegex(ValidationError, "Company day"):
            self.order(person=self.tech, **plan)

    def test_a_holiday_in_the_plan(self):
        """Also when the plan is only a part of the day, or the day of it."""
        self.leave("Company day")
        for start, hours in (("2026-12-10 08:00:00", 1), ("2026-12-09 20:00:00", 60)):
            with (
                self.subTest(start=start),
                self.assertRaisesRegex(ValidationError, "Company day"),
            ):
                self.order(start=start, scheduled_duration=hours)
        self.order(start="2026-12-11 08:00:00", scheduled_duration=1)
        ends = self.order(start="2026-12-09 08:00:00", scheduled_duration=1)
        with self.assertRaisesRegex(ValidationError, "Company day"):
            ends.scheduled_duration = 30

    def test_it_names_the_day_of_the_holiday(self):
        self.env.company.resource_calendar_id.tz = "Europe/Amsterdam"
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Yard closed",
                "date_from": "2026-12-10 23:00:00",
                "date_to": "2026-12-12 22:59:59",
            }
        )
        with self.assertRaisesRegex(
            ValidationError, "12/11/2026 - 12/12/2026 is a holiday: Yard closed"
        ):
            self.order(start="2026-12-09 08:00:00", scheduled_duration=60)

    def test_planned_before_the_holiday_was_known(self):
        order = self.order(person=self.tech, scheduled_duration=1)
        self.leave("Company day")
        order.person_id = self.other
        self.assertEqual(order.person_id, self.other)
        self.assertIn("Company day", order.pan_plan_warning)
        with self.assertRaisesRegex(ValidationError, "Company day"):
            order.scheduled_date_start = "2026-12-10 12:00:00"

    def test_a_holiday_of_another_working_schedule(self):
        there, here = self.env["resource.calendar"].create(
            [{"name": "There"}, {"name": "Here"}]
        )
        self.leave("Their day").calendar_id = there
        self.tech.calendar_id = here
        plan = {"start": "2026-12-09 08:00:00", "scheduled_duration": 60}
        order = self.order(person=self.tech, **plan)
        self.assertFalse(order.pan_plan_warning)
        self.other.calendar_id = there
        with self.assertRaisesRegex(ValidationError, "Their day"):
            order.person_id = self.other
        with self.assertRaisesRegex(ValidationError, "Their day"):
            self.order(person=self.tech, person_ids=[(4, self.other.id)], **plan)

    def test_the_technician_hears_it(self):
        Order = self.env["fsm.order"].with_user(self.planner)
        Order = Order.with_context(tracking_disable=False)
        order = Order.create({"location_id": self.location.id})

        def told(user):
            return (
                self.env["mail.message"]
                .sudo()
                .search_count(
                    [
                        ("model", "=", "fsm.order"),
                        ("res_id", "=", order.id),
                        ("message_type", "=", "user_notification"),
                        ("partner_ids", "in", user.partner_id.ids),
                    ]
                )
            )

        order.person_id = self.tech
        self.assertEqual(told(self.tech_user), 1)
        order.person_ids = self.other
        self.assertEqual((told(self.tech_user), told(self.other_user)), (1, 1))
        order.write({"person_id": self.tech.id, "pan_title": "Boiler"})
        self.assertEqual(told(self.tech_user), 1)
        self.assertNotIn(self.tech_user.partner_id, order.message_partner_ids)

    def test_a_job_of_several_days_is_there_every_day(self):
        order = self.order(
            person=self.tech, start="2026-12-09 08:00:00", scheduled_duration=56
        )
        Order = self.env["fsm.order"].with_user(self.tech_user)
        for day, there in (("08", 0), ("09", 1), ("10", 1), ("11", 1), ("12", 0)):
            with self.subTest(day=day), self.at(f"2026-12-{day} 09:00:00"):
                found = Order.search(Order._pan_my_work_today_domain())
                self.assertEqual(order in found, bool(there))

    def test_the_calendar_makes_no_order_named_after_the_work(self):
        view = self.env["fsm.order"].get_view(view_type="calendar")
        self.assertIn('quick_create="0"', view["arch"])

    def test_search_finds_the_subject_and_the_customer(self):
        """What is typed in the search bar goes to its first field."""
        arch = self.env["fsm.order"].get_view(view_type="search")["arch"]
        first = etree.fromstring(arch).find(".//field")
        order = self.order(pan_title="Boiler 7 leaks")
        for typed in (order.name, "boiler 7", self.location.name):
            domain = safe_eval(first.get("filter_domain"), {"self": typed})
            self.assertIn(order, self.env["fsm.order"].search(domain), typed)

    def test_the_filters_late_and_working_now(self):
        arch = etree.fromstring(
            self.env["fsm.order"].get_view(view_type="search")["arch"]
        )
        Order = self.env["fsm.order"]
        with self.at("2026-12-10 12:00:00"):
            late = self.order(person=self.tech, start="2026-12-09 08:00:00")
            today = self.order(person=self.tech)
            busy = self.order(person=self.tech)
            self.make_employees()
            busy.with_user(self.tech_user).pan_action_start()
            done = self.order(person=self.tech, start="2026-12-09 08:00:00")
            done.action_complete()

            def found(name):
                domain = arch.find(f".//filter[@name='{name}']").get("domain")
                return Order.search(safe_eval(domain)) & (late | today | busy | done)

            self.assertEqual(found("pan_late"), late)
            self.assertEqual(found("pan_working"), busy)
