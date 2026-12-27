# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import START, STOP, TimelineCase


@tagged("post_install", "-at_install")
class TestDrag(TimelineCase):
    """What a drag writes, and what it is refused for."""

    def assertPlan(self, order, start, stop):
        dates = [fields.Datetime.to_string(order[name]) for name in (START, STOP)]
        self.assertEqual(dates, [start, stop])

    def test_to_another_time(self):
        order = self.plan(self.tech)
        self.drag(order, **{START: "2026-12-11 09:00:00", STOP: "2026-12-11 11:00:00"})
        self.assertPlan(order, "2026-12-11 09:00:00", "2026-12-11 11:00:00")

    def test_one_side(self):
        """The other side stays, and the length follows."""
        order = self.plan(self.tech)
        self.drag(order, **{STOP: "2026-12-10 12:00:00"})
        self.assertPlan(order, "2026-12-10 08:00:00", "2026-12-10 12:00:00")
        self.assertEqual(order.scheduled_duration, 4)
        self.drag(order, **{START: "2026-12-10 09:00:00"})
        self.assertPlan(order, "2026-12-10 09:00:00", "2026-12-10 12:00:00")
        self.assertEqual(order.scheduled_duration, 3)

    def test_over_the_clock_change(self):
        """From Friday to Monday over the last Sunday of March: 9:00 stays 9:00."""
        order = self.plan(self.tech, "2027-03-26 08:00:00")
        self.drag(order, **{START: "2027-03-29 07:00:00", STOP: "2027-03-29 09:00:00"})
        self.assertPlan(order, "2027-03-29 07:00:00", "2027-03-29 09:00:00")
        self.assertEqual(order.scheduled_duration, 2)

    def test_to_another_worker(self):
        order = self.plan(self.tech)
        self.drag(order, pan_worker_ids=[[3, self.tech.id], [4, self.other.id]])
        self.assertEqual(order.person_id, self.other)
        self.assertFalse(order.person_ids)
        self.assertPlan(order, "2026-12-10 08:00:00", "2026-12-10 10:00:00")

    def test_one_of_several_workers(self):
        third = self.env["fsm.person"].create({"name": "Kim"})
        both = (self.tech | self.other).ids
        order = self.plan(self.tech, person_ids=[(6, 0, both)])
        # Who comes along is somebody else now.
        self.drag(order, pan_worker_ids=[[3, self.other.id], [4, third.id]])
        self.assertEqual(order.person_id, self.tech)
        self.assertEqual(order.person_ids, self.tech | third)
        # And the lead.
        self.drag(order, pan_worker_ids=[[3, self.tech.id], [4, self.other.id]])
        self.assertEqual(order.person_id, self.other)
        self.assertEqual(order.person_ids, self.other | third)
        # Off the lead's row: who is left leads.
        self.drag(order, pan_worker_ids=[[3, self.other.id]])
        self.assertEqual(order.person_id, third)
        self.assertEqual(order.pan_worker_ids, third)

    def test_onto_a_worker_who_is_on_it(self):
        order = self.plan(self.tech, person_ids=[(6, 0, self.other.ids)])
        self.drag(order, pan_worker_ids=[[3, self.tech.id], [4, self.other.id]])
        self.assertEqual(order.person_id, self.other)
        self.assertEqual(order.pan_worker_ids, self.other)

    def test_to_nobody_and_back(self):
        """Unassigned is New again, with a worker it is Scheduled."""
        order = self.plan(self.tech)
        scheduled = order.stage_id
        self.drag(order, pan_worker_ids=[[3, self.tech.id]])
        self.assertFalse(order.person_id)
        self.assertNotEqual(order.stage_id, scheduled)
        self.drag(order, pan_worker_ids=[[4, self.tech.id]])
        self.assertEqual(order.person_id, self.tech)
        self.assertEqual(order.stage_id, scheduled)

    def test_the_worker_hears_it(self):
        order = self.plan(self.tech).with_context(tracking_disable=False)
        self.drag(order, pan_worker_ids=[[3, self.tech.id], [4, self.other.id]])
        note = self.env["mail.message"].search(
            [("partner_ids", "in", self.other_user.partner_id.ids)], limit=1
        )
        self.assertIn(order.name, note.body)

    def test_somebody_else_was_first(self):
        order = self.plan(self.tech)
        old = self.seen(order)
        order.sudo().person_id = self.other
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            order.pan_gantt_write({START: "2026-12-11 08:00:00"}, old)
        self.assertPlan(order, "2026-12-10 08:00:00", "2026-12-10 10:00:00")
        self.assertEqual(order.person_id, self.other)

    def test_a_holiday(self):
        """Refused with the name of the day, also by a change of the worker."""
        self.day_off("Winter closing", "2026-12-11")
        order = self.plan(self.tech)
        with self.assertRaisesRegex(ValidationError, "Winter closing"):
            self.drag(
                order, **{START: "2026-12-11 08:00:00", STOP: "2026-12-11 10:00:00"}
            )

    def test_a_holiday_of_who_had_it(self):
        """A day off of the working schedule of the one is no reason not to give
        it to the other: both changes are one write."""
        part_time = self.calendar.copy({"name": "Part time"})
        self.tech.calendar_id = part_time
        self.other.calendar_id = self.calendar
        order = self.plan(self.tech)
        self.day_off("Free Friday", "2026-12-11", calendar_id=part_time.id)
        self.drag(
            order,
            pan_worker_ids=[[3, self.tech.id], [4, self.other.id]],
            **{START: "2026-12-11 08:00:00", STOP: "2026-12-11 10:00:00"},
        )
        self.assertEqual(order.person_id, self.other)

    def test_started_signed_or_closed(self):
        """Refused by the server too: the screen can be an old one."""
        self.make_employees()
        with self.at("2026-12-10 08:00:00"):
            started, signed, closed = (self.plan(self.tech) for __ in range(3))
            old = [self.seen(order) for order in (started, signed, closed)]
            self.as_tech(started.sudo(False)).pan_action_start()
            signed.sudo().signed_on = "2026-12-10 09:00:00"
            closed.sudo().stage_id = self.env.ref("fieldservice.fsm_stage_cancelled")
            for order, seen, why in zip(
                (started, signed, closed),
                old,
                ("is started", "customer signed", "is closed"),
                strict=True,
            ):
                self.assertTrue(order.pan_timeline_fixed)
                with self.assertRaisesRegex(UserError, why):
                    order.pan_gantt_write({STOP: "2026-12-10 12:00:00"}, seen)

    def test_an_unplanned_order(self):
        """It keeps the length it has, and takes what was drawn without one."""
        Order = self.env["fsm.order"].with_user(self.planner)
        long, loose = self.plan(None, None, 3), self.plan(None, None, 0)
        there = [("pan_worker_ids", "in", [self.tech.id, False])]
        self.assertLessEqual(long | loose, Order.search(there))
        vals = {
            START: "2026-12-10 08:00:00",
            STOP: "2026-12-10 09:00:00",
            "pan_worker_ids": [[4, self.tech.id]],
        }
        long.pan_gantt_plan(dict(vals), START, STOP)
        loose.pan_gantt_plan(dict(vals), START, STOP)
        self.assertPlan(long, "2026-12-10 08:00:00", "2026-12-10 11:00:00")
        self.assertPlan(loose, "2026-12-10 08:00:00", "2026-12-10 09:00:00")
        self.assertEqual((long | loose).person_id, self.tech)
        # Pressed twice, or a colleague was first.
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            long.pan_gantt_plan(dict(vals), START, STOP)

    def test_a_copy(self):
        order = self.plan(self.tech)
        copy = order.copy(
            {
                START: "2026-12-11 08:00:00",
                STOP: "2026-12-11 10:00:00",
                "pan_worker_ids": [[6, 0, self.other.ids]],
            }
        )
        self.assertEqual(copy.person_id, self.other)
        self.assertEqual(order.person_id, self.tech)
        self.assertEqual(copy.scheduled_duration, 2)

    def test_search_by_worker(self):
        lead = self.plan(self.tech)
        along = self.plan(self.other, person_ids=[(6, 0, self.tech.ids)])
        nobody = self.plan(None)
        Order = self.env["fsm.order"]
        ours = [("id", "in", (lead | along | nobody).ids)]

        def found(*condition):
            return Order.search(ours + [condition]).sudo()

        self.assertEqual(
            found("pan_worker_ids", "in", self.tech.ids), (lead | along).sudo()
        )
        self.assertEqual(found("pan_worker_ids", "=", False), nobody.sudo())
        self.assertEqual(found("pan_worker_ids", "!=", False), (lead | along).sudo())
        self.assertEqual(
            found("pan_worker_ids", "not in", self.other.ids), (lead | nobody).sudo()
        )
        self.assertEqual(
            found("pan_worker_ids", "ilike", "tess"), (lead | along).sudo()
        )
