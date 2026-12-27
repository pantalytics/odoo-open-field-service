# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, datetime

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user

from .common import PNG
from .test_repeat import RepeatCase

REPORTS = "pan_report_ids"  # nobody reads these


class TestRepeatHoliday(RepeatCase):
    def holiday(self, day):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Christmas",
                "date_from": f"{day} 00:00:00",
                "date_to": f"{day} 22:59:59",
                "company_id": self.env.company.id,
            }
        )

    def asked(self, order):
        return order.activity_ids.filtered(lambda a: a.summary == "Plan another day")

    def test_the_visit_is_made_and_the_planner_sees_it(self):
        self.holiday("2026-12-25")
        series, order = self.series("week", start="2026-12-11 08:00:00")
        self.assertEqual(self.planned(series)[:4], ["12-11", "12-18", "12-25", "01-01"])
        visit = self.visits(series)[2]
        self.assertEqual(self.asked(visit).user_id, self.planner)
        self.assertIn("Christmas", self.asked(visit).note)
        self.assertIn("Christmas", visit.pan_plan_warning)
        Order = self.env["fsm.order"].with_user(self.planner)
        self.assertEqual(Order.search([("pan_on_holiday", "=", True)]), visit)
        self.assertNotIn(visit, Order.search([("pan_on_holiday", "=", False)]))
        visit.with_user(self.planner).scheduled_date_start = "2026-12-24 08:00:00"
        self.assertFalse(self.asked(visit))
        self.assertEqual(self.planned(series)[2:4], ["12-24", "01-01"])
        # All of them an hour later: also the one of the holiday.
        order.write(
            {
                "scheduled_date_start": "2026-12-11 09:00:00",
                "pan_repeat_update": "later",
            }
        )
        self.assertEqual(self.planned(series)[:3], ["12-11", "12-18", "12-25"])
        self.assertTrue(self.asked(visit))
        visit.with_user(self.planner).action_cancel()
        self.assertFalse(self.asked(visit))

    def test_by_hand_it_is_still_refused(self):
        """Nor does a context that somebody sends help."""
        self.holiday("2026-12-25")
        _series, order = self.series("week", start="2026-12-11 08:00:00")
        order = order.with_context(pan_repeat_making=True)
        with self.assertRaisesRegex(ValidationError, "holiday"):
            order.scheduled_date_start = "2026-12-25 08:00:00"

    def test_entered_later(self):
        series, _order = self.series("week", start="2026-12-11 08:00:00")
        self.holiday("2026-12-25")
        Order = self.env["fsm.order"].with_user(self.planner)
        found = Order.search([("pan_on_holiday", "=", True)])
        self.assertEqual(found, self.visits(series)[2])


class TestRepeatChange(RepeatCase):
    def start(self, order, user=None):
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.make_employees()
        order.with_user(self.tech_user).pan_action_start()

    def test_this_visit_only(self):
        series, order = self.series("week")
        visit = self.visits(series)[2].with_user(self.planner)
        visit.write(
            {"scheduled_date_start": "2026-12-28 10:00:00", "person_id": self.other.id}
        )
        days = self.planned(series)
        self.assertEqual(days[:4], ["12-10", "12-17", "12-28", "12-31"])
        others = self.visits(series) - visit.sudo(False).with_user(self.env.user)
        self.assertEqual(others.person_id, self.tech)
        with self.at("2027-01-15 08:00:00"):
            self.job(series)
        self.assertEqual(self.visits(series)[-1].person_id, self.tech)

    def test_this_and_later(self):
        series, _order = self.series("week")
        visits = self.visits(series)
        self.start(visits[4])
        visits[5].write({"signature": PNG, "signed_by": "Ada"})
        visits[6].action_complete()
        visits[2].with_user(self.planner).write(
            {
                "pan_title": "Pump",
                "person_id": self.other.id,
                "tag_ids": [Command.set(self.env["fsm.tag"].create({"name": "x"}).ids)],
                "scheduled_duration": 3,
                "pan_repeat_update": "later",
            }
        )
        titles = visits.mapped("pan_title")
        self.assertEqual(
            titles[:8], ["Boiler"] * 2 + ["Pump"] * 2 + ["Boiler"] * 3 + ["Pump"]
        )
        self.assertEqual(visits[7].person_id, self.other)
        self.assertEqual(visits[7].tag_ids.name, "x")
        self.assertEqual(visits[7].scheduled_date_end, datetime(2027, 1, 28, 11))
        self.assertEqual(series.title, "Pump")
        with self.at("2027-01-15 08:00:00"):
            self.job(series)
        last = self.visits(series)[-1]
        self.assertEqual((last.pan_title, last.person_id), ("Pump", self.other))

    def test_another_time_and_another_weekday(self):
        series, _order = self.series("week")
        visits = self.visits(series)
        number = len(visits)
        visits[1].with_user(self.planner).write(
            {
                "scheduled_date_start": "2026-12-18 12:00:00",
                "pan_repeat_update": "later",
            }
        )
        self.assertEqual(self.planned(series)[:4], ["12-10", "12-18", "12-25", "01-01"])
        self.assertEqual(visits[3].scheduled_date_start.hour, 12)
        self.assertEqual(series.rhythm, "Every week: Fri")
        self.assertLessEqual(len(self.visits(series)), number)
        with self.at("2027-01-15 08:00:00"):
            self.job(series)
        days = self.visits(series).mapped("pan_repeat_date")
        self.assertEqual(len(days), len(set(days)))
        self.assertEqual({day.weekday() for day in days[1:]}, {4})

    def test_another_time_keeps_the_31st(self):
        series, _order = self.series(start="2027-01-31 08:00:00")
        with self.at("2027-02-01 08:00:00"):
            self.job(series)
            february = self.visits(series)[1].with_user(self.planner)
            february.write(
                {
                    "scheduled_date_start": "2027-02-28 13:00:00",
                    "pan_repeat_update": "later",
                }
            )
        self.assertEqual(self.planned(series), ["01-31", "02-28", "03-31", "04-30"])
        self.assertEqual(
            self.visits(series)[2].scheduled_date_start, datetime(2027, 3, 31, 12)
        )

    def test_another_rhythm(self):
        """The visits there are go to the new days, too many are cancelled."""
        series, order = self.series("week")
        visits = self.visits(series)
        order.write({"pan_repeat_unit": "month"})
        self.assertEqual(self.planned(series), ["12-10", "01-10", "02-10"])
        self.assertEqual(visits[1].scheduled_date_start.date(), date(2027, 1, 10))
        self.assertEqual(visits[3].stage_id.name, "Cancelled")
        order.write({"pan_repeat_unit": "week", "pan_repeat_interval": 2})
        self.assertEqual(self.planned(series)[:3], ["12-10", "12-24", "01-07"])
        self.job(series)
        days = [d for d in self.visits(series).mapped("pan_repeat_date") if d]
        self.assertEqual(len(days), len(set(days)))

    def test_fewer_and_more_of_a_number(self):
        series, order = self.series(
            "week", pan_repeat_type="after", pan_repeat_number=5
        )
        order.write({"pan_repeat_number": 2})
        self.assertEqual(self.planned(series), ["12-10", "12-17"])
        order.write({"pan_repeat_number": 3})
        self.assertEqual(self.planned(series), ["12-10", "12-17", "12-24"])
        self.job(series)
        self.assertEqual(len(self.planned(series)), 3)

    def test_what_was_started_keeps_its_day(self):
        series, order = self.series("week")
        visits = self.visits(series)
        self.start(visits[1])
        order.write({"pan_repeat_unit": "day", "pan_repeat_interval": 5})
        self.assertEqual(visits[1].scheduled_date_start, datetime(2026, 12, 17, 8))
        self.assertFalse(visits[1].is_closed)

    def test_cancel_this_or_later(self):
        series, _order = self.series("week")
        visits = self.visits(series).with_user(self.planner)
        self.start(visits[5])
        action = visits[1].pan_action_cancel_visits()
        dialog = self.env[action["res_model"]].with_user(self.planner)
        dialog.browse(action["res_id"]).action_confirm()
        self.assertEqual(self.planned(series)[:2], ["12-10", "12-24"])
        self.assertTrue(series.active)
        action = visits[3].pan_action_cancel_visits()
        asked = dialog.browse(action["res_id"])
        asked.visits = "later"
        asked.action_confirm()
        self.assertEqual(self.planned(series), ["12-10", "12-24", "01-14"])
        self.assertFalse(series.active or visits[0].pan_recurring)
        with self.assertRaisesRegex(UserError, "already closed"):
            asked.action_confirm()
        with self.at("2027-03-01 08:00:00"):
            self.job(series)
        self.assertEqual(len(self.planned(series)), 3)

    def test_stop(self):
        for planned, left in (("keep", 3), ("cancel", 0)):
            series, _order = self.series()
            action = series.with_user(self.planner).pan_action_stop()
            asked = self.env[action["res_model"]].with_user(self.planner)
            asked = asked.browse(action["res_id"])
            asked.planned = planned
            asked.action_confirm()
            self.assertFalse(series.active)
            self.assertEqual(len(self.planned(series)), left)
        # The switch does the same as keep, and on again is a new series.
        series, order = self.series()
        order.write({"pan_recurring": False})
        self.assertFalse(series.active)
        order.write({"pan_recurring": True, "pan_repeat_unit": "year"})
        self.assertNotEqual(order.pan_repeat_id, series)
        self.assertEqual(len(self.planned(series)), 2)

    def test_the_technician_can_not_do_one(self):
        """It goes back to the planner, the series goes on, and nothing is made twice."""
        series, _order = self.series("week")
        visit = self.visits(series)[1]
        visit.with_user(self.tech_user)._pan_cant_do("Ill")
        self.assertFalse(visit.scheduled_date_start)
        note = visit.message_ids.filtered(lambda m: "Ill" in (m.body or ""))
        self.assertEqual(note.partner_ids, self.planner.partner_id)
        number = len(self.visits(series))
        self.job(series)
        self.assertEqual(len(self.visits(series)), number)

    def test_switched_on_twice(self):
        series, order = self.series()
        order.write({"pan_recurring": True, "pan_repeat_unit": "month"})
        self.assertEqual(order.pan_repeat_id, series)
        self.assertEqual(len(self.visits(series)), 3)


class TestRepeatMessages(RepeatCase):
    def test_one_message_for_a_series(self):
        series, order = self.series("week", person_ids=[Command.set(self.other.ids)])
        for user in (self.tech_user, self.other_user):
            told = self.told(user)
            self.assertEqual(len(told), 1)
            self.assertIn("Every week", told.body)
            self.assertIn("12/17/2026", told.body)
        with self.at("2027-01-15 08:00:00"):
            self.job(series)
        self.assertEqual(len(self.told(self.tech_user)), 1)
        # Somebody else from here on: one for who is new.
        third = new_test_user(
            self.env, login="tech3", groups="pan_field_service.group_technician"
        )
        worker = self.env["fsm.person"].create({"partner_id": third.partner_id.id})
        order.write({"person_id": worker.id, "pan_repeat_update": "later"})
        self.assertEqual(len(self.told(third)), 1)
        self.assertEqual(len(self.told(self.other_user)), 1)
        # One visit: as with any order.
        visit = self.visits(series)[3].with_user(self.planner)
        visit.person_id = self.tech
        self.assertEqual(len(self.told(self.tech_user)), 2)

    def test_in_the_language_of_the_worker(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"].search(
            [("name", "=", "pan_field_service")]
        )._update_translations(["nl_NL"])
        self.tech_user.lang = "nl_NL"
        self.series("week")
        told = self.told(self.tech_user).body
        self.assertIn("is voor jou", told)
        self.assertIn("17-12-2026", told)

    def test_next_to_an_order_that_does_not_come_back(self):
        plain = {"location_id": self.location.id, "person_id": self.other.id}
        start = {"person_id": self.tech.id, "scheduled_date_start": "2026-12-10 08:00"}
        start["scheduled_date_start"] += ":00"
        self.env["fsm.order"].with_user(self.planner).create(
            [plain, {**plain, **start, "pan_recurring": True}]
        )
        self.assertEqual(len(self.told(self.other_user)), 1)
        self.assertEqual(len(self.told(self.tech_user)), 1)


class TestRepeatRights(RepeatCase):
    def test_a_technician_reads_and_changes_nothing(self):
        series, order = self.series()
        mine = order.with_user(self.tech_user)
        self.env.invalidate_all()
        ours = [n for n in mine._fields if n.startswith("pan_re") and n != REPORTS]
        self.assertEqual(mine.read(ours)[0]["pan_repeat_id"][0], series.id)
        with self.assertRaises(AccessError):
            series.with_user(self.tech_user).read(["title"])
        for vals in (
            {"pan_recurring": False},
            {"pan_repeat_unit": "day"},
            {"pan_repeat_update": "later", "resolution": "x"},
            {"pan_repeat_id": False},
            {"pan_repeat_date": "2026-12-01"},
        ):
            with self.subTest(vals), self.assertRaises(AccessError):
                mine.write(vals)
        for button in ("pan_action_cancel_visits",):
            with self.assertRaises(AccessError):
                getattr(mine, button)()

    def test_the_planner_writes_on_the_order_only(self):
        """What the job makes as superuser never comes from a screen."""
        series, order = self.series()
        mine = series.with_user(self.planner)
        for vals in ({"values": {"x": 1}}, {"active": False}, {"title": "x"}):
            with self.subTest(vals), self.assertRaises(AccessError):
                mine.write(vals)
        with self.assertRaises(AccessError):
            mine.create({"company_id": self.env.company.id})
        with self.assertRaises(AccessError):
            mine.read(["values"])
        other = self.order().with_user(self.planner)
        with self.assertRaises(AccessError):
            other.write({"pan_repeat_id": series.id})
        with self.assertRaises(AccessError):
            other.with_context(default_pan_repeat_id=series.id).create(
                {"location_id": self.location.id}
            )

    def test_a_user_who_plans_nothing(self):
        series, order = self.series()
        user = new_test_user(self.env, "own", groups="fieldservice.group_fsm_user")
        self.assertEqual(series.with_user(user).title, "Boiler")
        with self.assertRaises(AccessError):
            series.with_user(user).pan_action_stop()
        with self.assertRaises(AccessError):
            order.with_user(user).write({"pan_repeat_unit": "day"})

    def test_companies(self):
        company = self.env["res.company"].create(
            {"name": "Company B", "pan_repeat_ahead": 1}
        )
        theirs = new_test_user(
            self.env,
            "plan_b",
            groups="fieldservice.group_fsm_dispatcher",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
            tz="Europe/Amsterdam",
        )
        series, order = self.series()
        for method in ("read", "pan_action_stop"):
            with self.assertRaises(AccessError):
                getattr(series.with_user(theirs), method)()
        dialog = self.env["pan.fsm.repeat.stop"].with_user(theirs)
        with self.assertRaises(AccessError):
            dialog.create({"repeat_id": series.id}).action_confirm()
        self.planner_a, self.planner = self.planner, theirs
        site = self.env["fsm.location"].create(
            {"name": "B", "owner_id": self.customer.id}
        )
        second, first = self.series("week", location_id=site.id)
        # A month ahead, and the job is of another company.
        self.assertEqual(self.planned(second), ["12-10", "12-17", "12-24", "12-31"])
        with self.at("2026-12-15 08:00:00"):
            self.job(second)
        visits = self.visits(second)
        self.assertEqual(self.planned(second)[-2:], ["01-07", "01-14"])
        self.assertEqual(visits.company_id, company)
        self.assertEqual(visits.team_id.company_id, company)
        self.assertEqual(set(visits.stage_id.mapped("name")), {"Scheduled"})
        with self.assertRaises(AccessError):
            second.with_user(self.planner_a).read(["title"])

    def test_an_order_that_goes_to_another_company(self):
        series, order = self.series()
        company = self.env["res.company"].create({"name": "Company B"})
        team = self.env["fsm.team"].create({"name": "B", "company_id": company.id})
        order.sudo().write({"company_id": company.id, "team_id": team.id})
        self.assertFalse(order.pan_repeat_id)
        self.job(series)
        self.assertEqual(self.planned(series), ["01-10", "02-10"])

    def test_the_setting(self):
        settings = self.env["res.config.settings"].create({"pan_repeat_ahead": 6})
        settings.execute()
        self.assertEqual(len(self.planned(self.series()[0])), 6)
        with self.assertRaises(ValidationError):
            self.env.company.pan_repeat_ahead = 0


class TestRepeatImport(RepeatCase):
    """As Migrate brings them: the rhythm, and orders that name it."""

    def test_it_goes_on_after_the_last_one(self):
        series = self.env["pan.fsm.repeat"].create(
            {"repeat_interval": 1, "repeat_unit": "month", "repeat_type": "forever"}
        )
        messages = self.env["mail.message"].search_count([])
        orders = self.env["fsm.order"].create(
            [
                {
                    "location_id": self.location.id,
                    "person_id": self.tech.id,
                    "scheduled_date_start": start,
                    "pan_title": title,
                    "pan_repeat_id": series.id,
                }
                for start, title in (
                    ("2026-11-12 08:00:00", "Old"),
                    ("2026-12-12 08:00:00", "New"),
                )
            ]
        )
        self.assertFalse(self.told(self.tech_user))
        self.assertEqual(len(self.visits(series)), 2)
        self.job(series)
        self.assertEqual(self.planned(series), ["11-12", "12-12", "01-12", "02-12"])
        self.assertEqual(self.visits(series)[-1].pan_title, "New")
        self.assertEqual(series.made, 4)
        self.assertEqual(orders[1].pan_repeat_date, date(2026, 12, 12))
        self.assertFalse(self.told(self.tech_user))
        self.assertGreaterEqual(self.env["mail.message"].search_count([]), messages)

    def test_an_old_one_that_ended(self):
        series = self.env["pan.fsm.repeat"].create(
            {
                "repeat_unit": "week",
                "repeat_type": "until",
                "repeat_until": "2025-01-01",
            }
        )
        self.order(start="2024-12-20 08:00:00", pan_repeat_id=series.id)
        self.job(series)
        self.assertEqual(len(self.visits(series)), 1)
        self.assertFalse(series.active)

    def test_without_orders_it_waits(self):
        series = self.env["pan.fsm.repeat"].create({"repeat_unit": "week"})
        self.job(series)
        self.assertTrue(series.active)
        self.assertFalse(series.problem)
