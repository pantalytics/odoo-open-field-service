# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

import pytz

from odoo import api, fields, models
from odoo.fields import Domain

HOUR = 3600
# Longer than this is not one day's work: only the working hours in it count.
ONE_DAY = 16


class FSMOrder(models.Model):
    """What the timeline shows of an order. For all orders of a month at once:
    the warning of the form (pan_plan_warning) searches for every order."""

    _inherit = "fsm.order"

    pan_planned_hours = fields.Float(
        string="Planned hours", compute="_compute_pan_planned_hours"
    )
    pan_timeline_warning = fields.Char(
        string="Warning", compute="_compute_pan_timeline_warning"
    )
    pan_timeline_late = fields.Boolean(compute="_compute_pan_timeline_state")
    pan_timeline_fixed = fields.Boolean(compute="_compute_pan_timeline_state")

    @api.depends(
        "stage_id",
        "scheduled_date_end",
        "pan_timer_running",
        "pan_started_at",
        "signed_on",
    )
    def _compute_pan_timeline_state(self):
        now = fields.Datetime.now()
        for order in self:
            end = order.scheduled_date_end or order.scheduled_date_start
            order.pan_timeline_late = bool(
                end
                and end < now
                and not order.is_closed
                and not order.pan_timer_running
            )
            order.pan_timeline_fixed = bool(order._pan_timeline_why_fixed())

    def _pan_timeline_why_fixed(self):
        """Why the plan of this order is not moved any more, or nothing."""
        self.ensure_one()
        if self.is_closed:
            return self.env._("%s is closed.", self.display_name)
        if self._pan_is_signed():
            return self.env._("The customer signed %s.", self.display_name)
        if self.pan_timer_running or self.pan_started_at:
            return self.env._("%s is started.", self.display_name)
        return False

    # Hours

    @api.depends(
        "scheduled_date_start",
        "scheduled_date_end",
        "person_id.calendar_id",
        "company_id",
        "stage_id",
    )
    def _compute_pan_planned_hours(self):
        """How much of a working day the plan takes: without the break in it,
        and of a plan of several days not the nights."""
        self.pan_planned_hours = 0
        planned = self.filtered(
            lambda o: (
                o.scheduled_date_start
                and o.scheduled_date_end
                and o.scheduled_date_end > o.scheduled_date_start
                # A cancelled order takes nobody's time.
                and (not o.is_closed or o.stage_id.is_invoiceable)
            )
        )
        for calendar, orders in planned.grouped(
            lambda o: (
                o.person_id.sudo().calendar_id
                or o.company_id.sudo().resource_calendar_id
            )
        ).items():
            work, breaks = orders._pan_timeline_calendar(calendar)
            for order in orders:
                start, end = order.scheduled_date_start, order.scheduled_date_end
                hours = (end - start).total_seconds() / HOUR
                if hours <= ONE_DAY:
                    worked = hours - self._pan_timeline_overlap(breaks, start, end)
                else:
                    worked = self._pan_timeline_overlap(work, start, end)
                order.pan_planned_hours = worked if worked > 0 else hours

    def _pan_timeline_calendar(self, calendar):
        """The working hours and the breaks around these orders, in UTC."""
        if not calendar or calendar.flexible_hours:
            return [], []
        first, last = (
            pytz.utc.localize(moment)
            for moment in (
                min(self.mapped("scheduled_date_start")),
                max(self.mapped("scheduled_date_end")),
            )
        )
        return [
            [
                (
                    start.astimezone(pytz.utc).replace(tzinfo=None),
                    stop.astimezone(pytz.utc).replace(tzinfo=None),
                )
                for start, stop, __ in calendar._attendance_intervals_batch(
                    first, last, lunch=lunch
                )[False]
            ]
            for lunch in (False, True)
        ]

    @api.model
    def _pan_timeline_overlap(self, intervals, start, end):
        total = 0
        for first, last in intervals:
            if first >= end:
                break
            if last > start:
                total += (min(last, end) - max(first, start)).total_seconds()
        return total / HOUR

    # Warnings

    @api.depends(
        "person_id",
        "person_ids",
        "scheduled_date_start",
        "scheduled_date_end",
        "company_id",
        "stage_id",
    )
    @api.depends_context("uid", "allowed_company_ids")
    def _compute_pan_timeline_warning(self):
        self.pan_timeline_warning = False
        planned = self.filtered(lambda o: o.scheduled_date_start and not o.is_closed)
        if not planned:
            return
        double = planned._pan_timeline_double_booked()
        off = planned._pan_timeline_off()
        for order in planned:
            lines = []
            if order._origin.id in double:
                lines.append(self.env._("Double booked"))
            if order.id in off:
                lines.append(self.env._("Day off"))
            order.pan_timeline_warning = ", ".join(lines) or False

    def _pan_timeline_double_booked(self):
        """The ids of the orders with a worker who is on another order at the
        same time, by the rule of _pan_double_booked."""
        workers = self.pan_worker_ids
        if not workers:
            return set()
        start = min(self.mapped("scheduled_date_start"))
        end = max(order._pan_plan_end() for order in self)
        others = self.search(
            Domain("is_closed", "=", False)
            & Domain("pan_worker_ids", "in", workers.ids)
            & Domain("scheduled_date_start", "<=", end)
            & (
                Domain("scheduled_date_end", ">", start)
                | Domain("scheduled_date_start", ">=", start)
            )
        )
        by_worker = defaultdict(list)
        for order in others:
            plan = (order.scheduled_date_start, order._pan_plan_end(), order.id)
            for worker_id in order.pan_worker_ids.ids:
                by_worker[worker_id].append(plan)
        double = set()
        for plans in by_worker.values():
            plans.sort()
            for index, (first, stop, order_id) in enumerate(plans):
                for next_first, __, next_id in plans[index + 1 :]:
                    if next_first >= stop and next_first != first:
                        break
                    double |= {order_id, next_id}
        return double

    def _pan_timeline_off(self):
        """The ids of the orders on a day off, by the rules of _pan_holidays
        and _pan_days_off."""
        start = min(self.mapped("scheduled_date_start"))
        end = max(order._pan_plan_end() for order in self)
        everybody, personal = [], defaultdict(list)
        for leave in (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search([("date_from", "<=", end), ("date_to", ">", start)])
        ):
            row = (
                leave.date_from,
                leave.date_to,
                leave.company_id.id,
                leave.calendar_id.id,
            )
            if not leave.resource_id:
                everybody.append(row)
            elif leave.resource_id.user_id:
                personal[leave.resource_id.user_id.id].append(row)
        off = set()
        if not everybody and not personal:
            return off
        for order in self:
            first, last = order.scheduled_date_start, order._pan_plan_end()
            company = order.company_id.sudo()
            workers = order.pan_worker_ids.sudo()
            calendars = set(workers.calendar_id.ids)
            if not workers or workers.filtered(lambda w: not w.calendar_id):
                calendars.add(company.resource_calendar_id.id)
            leaves = [
                leave for leave in everybody if not leave[3] or leave[3] in calendars
            ]
            for user in workers.partner_id.user_ids:
                leaves += personal.get(user.id, ())
            if any(
                (date_from < last or date_from <= first)
                and date_to > first
                and company_id in (company.id, False)
                for date_from, date_to, company_id, __ in leaves
            ):
                off.add(order.id)
        return off
