# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, datetime

from odoo import Command
from odoo.addons.pan_field_service.models.repeat_dates import days_after, to_utc
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, new_test_user

from .common import PNG, FieldServiceCase


class TestRepeatDates(FieldServiceCase):
    """Counted from the first day, in the time zone of the series."""

    def days(self, first, number, *rule, after=None):
        found = days_after(first, after or first, *rule)
        return [str(next(found)) for _n in range(number)]

    def test_the_31st(self):
        self.assertEqual(
            self.days(date(2027, 1, 31), 4, 1, "month"),
            ["2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"],
        )
        self.assertEqual(
            self.days(date(2028, 2, 29), 4, 1, "year"),
            ["2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"],
        )

    def test_days_and_weeks(self):
        self.assertEqual(
            self.days(date(2026, 12, 30), 2, 3, "day"), ["2027-01-02", "2027-01-05"]
        )
        # Wednesday 2 December; every second week on Monday and Thursday.
        self.assertEqual(
            self.days(date(2026, 12, 2), 4, 2, "week", [0, 3]),
            ["2026-12-03", "2026-12-14", "2026-12-17", "2026-12-28"],
        )
        self.assertEqual(self.days(date(2026, 12, 2), 1, 1, "week"), ["2026-12-09"])

    def test_from_any_day_on_it_is_the_same_series(self):
        for rule in (
            (1, "day"),
            (3, "day"),
            (1, "week", [0, 6]),
            (3, "week", [2]),
            (1, "month"),
            (5, "month"),
            (2, "year"),
        ):
            every = self.days(date(2027, 1, 31), 40, *rule)
            for n in (0, 7, 25):
                after = date.fromisoformat(every[n])
                with self.subTest(rule=rule, after=after):
                    self.assertEqual(
                        self.days(date(2027, 1, 31), 5, *rule, after=after),
                        every[n + 1 : n + 6],
                    )

    def test_no_end_of_the_calendar(self):
        self.assertEqual(
            list(days_after(date(2027, 1, 1), date(2027, 1, 1), 9000, "year")), []
        )
        self.assertEqual(
            list(days_after(date(2027, 1, 1), date(2027, 1, 1), 2**31 - 1, "day")), []
        )

    def test_the_hour_that_is_skipped_or_there_twice(self):
        half_past_two = datetime(2027, 1, 1, 2, 30).time()
        zone = "Europe/Amsterdam"
        self.assertEqual(
            to_utc(date(2027, 3, 28), half_past_two, zone), datetime(2027, 3, 28, 1, 30)
        )
        self.assertEqual(
            to_utc(date(2027, 10, 31), half_past_two, zone),
            datetime(2027, 10, 31, 1, 30),
        )


class RepeatCase(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=False))
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia Planner",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )
        cls.env.company.pan_repeat_ahead = 3

    def setUp(self):
        super().setUp()
        self.enterContext(self.at("2026-12-01 08:00:00"))

    def series(self, unit="month", start="2026-12-10 08:00:00", **values):
        """A series that the planner switched on, and its first visit."""
        order = self.env["fsm.order"].with_user(self.planner)
        vals = {
            "location_id": self.location.id,
            "person_id": self.tech.id,
            "scheduled_date_start": start,
            "scheduled_duration": 2,
            "pan_title": "Boiler",
            "pan_recurring": True,
            "pan_repeat_interval": 1,
            "pan_repeat_unit": unit,
            "pan_repeat_type": "forever",
        }
        order = order.create({**vals, **values})
        return order.pan_repeat_id, order

    def visits(self, series):
        orders = self.env["fsm.order"].search([("pan_repeat_id", "=", series.id)])
        return orders.sorted("scheduled_date_start")

    def planned(self, series):
        """The days of the open visits."""
        orders = self.visits(series).filtered(lambda o: not o.is_closed)
        return [str(day.date())[5:] for day in orders.mapped("scheduled_date_start")]

    def job(self, series):
        series.sudo()._pan_make_alone()

    def told(self, user):
        return self.env["mail.message"].search(
            [
                ("model", "=", "fsm.order"),
                ("message_type", "=", "user_notification"),
                ("partner_ids", "in", user.partner_id.ids),
            ]
        )


class TestRepeat(RepeatCase):
    def test_on_the_form(self):
        Order = self.env["fsm.order"].with_user(self.planner)
        with Form(Order, "fieldservice.fsm_order_form") as form:
            form.pan_customer_id = self.customer
            form.pan_title = "Boiler"
            form.pan_recurring = True
            form.scheduled_date_start = "2027-01-30 08:00:00"
            form.scheduled_date_start = "2027-01-31 08:00:00"
            self.assertEqual(form.pan_repeat_unit, "month")
            self.assertTrue(form.pan_sun)
            self.assertFalse(form.pan_sat)
            for day in ("02/28/2027", "03/31/2027", "04/30/2027"):
                self.assertIn(day, form.pan_repeat_next)
        order = form.record
        self.assertTrue(order.pan_recurring)
        self.assertEqual(self.planned(order.pan_repeat_id), ["01-31", "02-28"])
        self.assertEqual(order.pan_repeat_count, 2)
        with Form(order, "fieldservice.fsm_order_form") as form:
            form.pan_title = "Boiler and pump"
        titles = self.visits(order.pan_repeat_id).mapped("pan_title")
        self.assertEqual(titles, ["Boiler and pump", "Boiler"])

    def test_it_asks_for_a_start(self):
        with self.assertRaisesRegex(UserError, "scheduled start"):
            self.series(start=False)

    def test_the_rule_is_checked(self):
        for wrong in (
            {"pan_repeat_interval": 0},
            {"pan_repeat_type": "until"},
            {"pan_repeat_type": "after", "pan_repeat_number": 0},
        ):
            with self.subTest(wrong), self.assertRaises(ValidationError):
                self.series(**wrong)

    def test_nine_o_clock_is_nine_o_clock(self):
        """The clock goes forward on 28 March 2027."""
        series, _order = self.series(start="2027-01-15 08:00:00")
        with self.at("2027-02-01 08:00:00"):
            self.job(series)
        self.assertEqual(series.tz, "Europe/Amsterdam")
        self.assertEqual(
            self.visits(series).mapped("scheduled_date_start"),
            [
                datetime(2027, 1, 15, 8),
                datetime(2027, 2, 15, 8),
                datetime(2027, 3, 15, 8),
                datetime(2027, 4, 15, 7),
            ],
        )
        last = self.visits(series)[-1]
        self.assertEqual(last.scheduled_date_end, datetime(2027, 4, 15, 9))
        self.assertEqual(last.request_early, last.scheduled_date_start)
        self.assertGreater(last.request_late, last.scheduled_date_start)

    def test_a_late_evening_is_the_day_there(self):
        """23:30 on the 31st in New York is the 1st in UTC."""
        self.tech_user.tz = "America/New_York"
        series, _order = self.series(start="2027-01-01 04:30:00")
        self.assertEqual(
            self.visits(series).mapped("pan_repeat_date"),
            [date(2026, 12, 31), date(2027, 1, 31), date(2027, 2, 28)],
        )

    def test_until_and_a_number(self):
        series, _order = self.series(
            "week", pan_repeat_type="until", pan_repeat_until="2026-12-24"
        )
        self.assertEqual(self.planned(series), ["12-10", "12-17", "12-24"])
        series, _order = self.series(
            "week", pan_repeat_type="after", pan_repeat_number=4
        )
        self.assertEqual(self.planned(series), ["12-10", "12-17", "12-24", "12-31"])
        with self.at("2027-06-01 08:00:00"):
            self.job(series)
        self.assertEqual(len(series.sudo().order_ids), 4)
        self.assertFalse(series.active)

    def test_days_of_the_week(self):
        series, _order = self.series(
            "week",
            pan_mon=True,
            pan_thu=True,
            pan_repeat_type="after",
            pan_repeat_number=4,
        )
        self.assertEqual(self.planned(series), ["12-10", "12-14", "12-17", "12-21"])
        self.assertEqual(series.rhythm, "Every week: Mon, Thu")

    def test_the_job_goes_on_and_makes_each_once(self):
        series, _order = self.series()
        self.assertEqual(self.planned(series), ["12-10", "01-10", "02-10"])
        self.job(series)
        self.assertEqual(len(self.visits(series)), 3)
        with self.at("2026-12-15 08:00:00"):
            self.job(series)
        self.assertEqual(self.planned(series)[-1], "03-10")

    def test_what_happened_to_a_visit_makes_no_second_one(self):
        series, _order = self.series("week")
        visits = self.visits(series)
        visits[1].with_user(self.planner).scheduled_date_start = "2026-12-20 08:00:00"
        visits[2].with_user(self.planner).action_cancel()
        visits[3].stage_id = self.env.ref("fieldservice.fsm_stage_new")
        visits[3].with_user(self.planner).unlink()
        before = self.planned(series)
        self.assertEqual(before[:3], ["12-10", "12-20", "01-07"])
        self.job(series)
        self.assertEqual(self.planned(series), before)
        # Nor when only the end changes.
        first = visits[0].with_user(self.planner)
        first.write({"pan_repeat_type": "until", "pan_repeat_until": "2027-02-25"})
        self.assertEqual(self.planned(series), before)
        first.write({"pan_repeat_until": "2027-01-15"})
        self.assertEqual(self.planned(series), ["12-10", "12-20", "01-07", "01-14"])
        first.write({"pan_repeat_until": "2027-01-21"})
        self.assertEqual(self.planned(series)[-2:], ["01-14", "01-21"])

    def test_nothing_in_the_past(self):
        """Switched on for a visit of last year, or a job that did not run."""
        series, _order = self.series(start="2025-12-10 08:00:00")
        self.assertEqual(self.planned(series), ["12-10", "12-10", "01-10", "02-10"])
        with self.at("2027-08-01 08:00:00"):
            self.job(series)
        days = self.visits(series).mapped("pan_repeat_date")
        self.assertEqual(days[-3:], [date(2027, n, 10) for n in (8, 9, 10)])
        self.assertNotIn(date(2027, 5, 10), days)

    def test_what_comes_along(self):
        kind = self.env["fsm.order.type"].create({"name": "Service"})
        tag = self.env["fsm.tag"].create({"name": "Contract"})
        gone = self.env["fsm.tag"].create({"name": "Old"})
        team = self.env["fsm.team"].create({"name": "North"})
        tool = self.env["fsm.equipment"].create({"name": "Boiler 1"})
        part = self.env["product.product"].create({"name": "Filter"})
        _series, order = self.series(
            type=kind.id,
            tag_ids=[Command.set((tag | gone).ids)],
            team_id=team.id,
            equipment_ids=[Command.set(tool.ids)],
            person_ids=[Command.set(self.other.ids)],
            description="<p>Clean it</p>",
            priority="2",
            pan_material_ids=[Command.create({"product_id": part.id, "quantity": 1})],
            pan_photo_ids=[Command.create({"name": "Before", "image_1920": PNG})],
        )
        following = self.visits(order.pan_repeat_id)[1]
        for name in ("type", "team_id", "person_id", "person_ids", "location_id"):
            self.assertEqual(following[name], order.sudo()[name], name)
        for name in ("tag_ids", "equipment_ids", "priority", "description"):
            self.assertEqual(following[name], order.sudo()[name], name)
        self.assertEqual(following.scheduled_duration, 2)
        self.assertEqual(following.stage_id.name, "Scheduled")
        self.assertNotEqual(following.name, order.name)
        self.assertFalse(following.pan_material_ids or following.pan_photo_ids)
        # Archived or deleted since: the visit is made without it.
        gone.unlink()
        self.tech.active = False
        with self.at("2027-01-15 08:00:00"):
            self.job(order.pan_repeat_id)
        following = self.visits(order.pan_repeat_id)[-1]
        self.assertEqual(str(following.pan_repeat_date), "2027-04-10")
        self.assertEqual((following.tag_ids, following.person_id), (tag, self.tech[:0]))
        self.assertEqual(following.stage_id.name, "New")

    def test_not_for_the_same_ticket_or_sale(self):
        order = self.order(person=self.tech)
        left_out = order._pan_not_repeated() & set(order._fields)
        self.assertFalse(left_out & set(order._pan_repeat_values()))

    def test_a_copy_is_no_visit_of_the_series(self):
        series, order = self.series()
        copy = order.copy()
        self.assertFalse(copy.pan_repeat_id or copy.pan_recurring)
        self.assertEqual(len(self.visits(series)), 3)

    def test_a_done_order_can_come_back(self):
        order = self.order(person=self.tech, start="2026-11-10 08:00:00")
        order.action_complete()
        order.with_user(self.planner).write(
            {"pan_recurring": True, "pan_repeat_interval": 1, "pan_repeat_unit": "year"}
        )
        self.assertTrue(order.is_closed)
        self.assertEqual(self.planned(order.pan_repeat_id), [])
        with self.at("2027-10-01 08:00:00"):
            self.job(order.pan_repeat_id)
        self.assertEqual(self.planned(order.pan_repeat_id), ["11-10"])

    def test_one_that_goes_wrong_stops_no_other(self):
        bad, _order = self.series()
        good, _order = self.series()
        bad.sudo().values = {**bad.sudo().values, "priority": "nonsense"}
        with self.at("2027-01-15 08:00:00"):
            with self.assertLogs("odoo.addons.pan_field_service", "WARNING"):
                with self.enter_registry_test_mode():
                    self.env.ref(
                        "pan_field_service.cron_make_visits"
                    ).method_direct_trigger()
        self.env.invalidate_all()
        self.assertEqual(self.planned(good)[-1], "04-10")
        self.assertEqual(self.planned(bad)[-1], "02-10")
        self.assertIn("were not made", bad.problem)
        bad.sudo().values = good.sudo().values
        with self.at("2027-01-15 08:00:00"):
            self.job(bad)
        self.assertEqual(self.planned(bad)[-1], "04-10")
        self.assertFalse(bad.problem)
