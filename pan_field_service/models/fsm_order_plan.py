# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import format_date, format_datetime

from . import languages
from .fsm_order import STAGE_NEW, STAGE_SCHEDULED

SCHEDULE = {"scheduled_date_start", "scheduled_date_end", "scheduled_duration"}


class FSMOrder(models.Model):
    """Planning: what the office sees and moves."""

    _inherit = "fsm.order"

    # A copy is the next visit: its plan and its work are still to come.
    scheduled_date_start = fields.Datetime(copy=False)
    scheduled_date_end = fields.Datetime(copy=False)
    request_early = fields.Datetime(copy=False)
    request_late = fields.Datetime(copy=False)
    date_start = fields.Datetime(copy=False)
    date_end = fields.Datetime(copy=False)
    resolution = fields.Html(copy=False)
    pan_plan_warning = fields.Text(compute="_compute_pan_plan_warning")

    @api.model_create_multi
    def create(self, vals_list):
        # A copy is made on the order copied, whose plan OCA would then take.
        orders = super(FSMOrder, self.browse()).create(vals_list)
        orders._pan_tell_workers({})
        return orders

    def write(self, vals):
        if len(self) > 1 and SCHEDULE & set(vals):
            # OCA works the end out from one order's start and duration.
            for order in self:
                order.write(dict(vals))
            return True
        before, holidays = {}, {}
        if {"person_id", "person_ids"} & set(vals):
            before = {order: order._pan_workers() for order in self}
            holidays = {order: order._pan_holidays() for order in self}
        res = super().write(vals)
        for order, known in holidays.items():
            # One that was there already did not stop the plan either.
            order._pan_refuse_holidays(known)
        if {"person_id", "scheduled_date_start"} & set(vals):
            self._pan_mark_unscheduled()
        if before:
            self._pan_tell_workers(before)
        return res

    def _calc_scheduled_dates(self, vals):
        """OCA ends an order that only gets another start at that start. It
        takes as long as it did."""
        if (
            vals.get("scheduled_date_start")
            and self
            and not vals.get("scheduled_date_end")
            and "scheduled_duration" not in vals
        ):
            vals["scheduled_duration"] = self.scheduled_duration
        return super()._calc_scheduled_dates(vals)

    @api.onchange("scheduled_date_end")
    def onchange_scheduled_date_end(self):
        """OCA fills in the actual start from the plan, also of an order that
        was started. Start does that."""

    def _pan_mark_unscheduled(self):
        """Without a worker or a time it is to be planned again."""
        new = self._pan_stage(STAGE_NEW)
        scheduled = self._pan_stage(STAGE_SCHEDULED)
        loose = self.filtered(
            lambda o: (
                o.stage_id == scheduled and not (o.person_id and o.scheduled_date_start)
            )
        )
        if new and scheduled and loose:
            loose.sudo().write({"stage_id": new.id})

    def _pan_workers(self):
        """The contacts of who is on the order."""
        order = self.sudo()
        return (order.person_id | order.person_ids).partner_id

    def _pan_tell_workers(self, before):
        """Who gets an order hears it, as with a task. Not from the system:
        an import or a scheduled action gives out hundreds."""
        context = self.env.context
        if self.env.su or context.get("tracking_disable") or context.get("import_file"):
            return
        for order in self.filtered(lambda o: not o.is_closed):
            new = order._pan_workers() - before.get(order, self.env["res.partner"])
            for user in new.user_ids.filtered(lambda u: not u.share) - self.env.user:
                lang = languages.reads(self.env, user.partner_id, order.company_id)
                reader = order.with_context(lang=lang)
                body = reader.env._(
                    "You have been assigned to work order %s.", order.display_name
                )
                reader.message_notify(
                    partner_ids=user.partner_id.ids,
                    subject=reader.env._("Work order %s", order.display_name),
                    body=Markup("<p>%s</p><p>%s</p>")
                    % (body, ", ".join(reader._pan_when_and_where(user))),
                    email_layout_xmlid="mail.mail_notification_layout",
                )

    def _pan_when_and_where(self, user):
        self.ensure_one()
        parts = [self.pan_customer_id.name, self.pan_address]
        if self.scheduled_date_start:
            tz = user.tz or self.env.user.tz
            when = format_datetime(
                self.env, self.scheduled_date_start, tz=tz, dt_format="short"
            )
            parts.insert(0, when)
        return [part for part in parts if part]

    @api.depends(
        "person_id",
        "person_ids",
        "scheduled_date_start",
        "scheduled_date_end",
        "scheduled_duration",
        "location_id",
        "stage_id",
    )
    def _compute_pan_plan_warning(self):
        for order in self:
            lines = []
            if not order.is_closed:
                if order.location_id and not (
                    order.location_id.street or order.location_id.city
                ):
                    lines.append(
                        self.env._("%s has no address.", order.location_id.display_name)
                    )
                if order.scheduled_date_start:
                    lines += order._pan_days_off() + order._pan_double_booked()
            order.pan_plan_warning = "\n".join(lines) or False

    def _pan_plan_end(self):
        return max(
            self.scheduled_date_end or self.scheduled_date_start,
            self.scheduled_date_start,
        )

    def _pan_double_booked(self):
        self.ensure_one()
        lines, start, end = [], self.scheduled_date_start, self._pan_plan_end()
        for worker in self.person_id | self.person_ids:
            worker = worker._origin
            others = self.search(
                Domain("id", "!=", self._origin.id)
                & Domain("is_closed", "=", False)
                & (
                    Domain("person_id", "=", worker.id)
                    | Domain("person_ids", "in", worker.ids)
                )
                & (
                    (
                        Domain("scheduled_date_start", "<", end)
                        & Domain("scheduled_date_end", ">", start)
                    )
                    | Domain("scheduled_date_start", "=", start)
                ),
                limit=3,
                order="scheduled_date_start",
            )
            for other in others:
                when = format_datetime(
                    self.env, other.scheduled_date_start, dt_format="short"
                )
                lines.append(
                    self.env._(
                        "%(worker)s is also planned on %(order)s, %(when)s.",
                        worker=worker.name,
                        order=other.display_name,
                        when=when,
                    )
                )
        return lines

    def _pan_leaves(self):
        """The days off that touch the plan, of the company and of people."""
        self.ensure_one()
        if not self.scheduled_date_start:
            return self.env["resource.calendar.leaves"]
        start, end = self.scheduled_date_start, self._pan_plan_end()
        before = Domain("date_from", "<", end)
        if start == end:
            before = Domain("date_from", "<=", start)
        return (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                before
                & Domain("date_to", ">", start)
                & Domain("company_id", "in", (self.company_id.id, False))
            )
        )

    def _pan_holidays(self):
        """Those of everybody who works on it: a day off of another working
        schedule is not theirs."""
        workers = self.person_id | self.person_ids
        calendars = workers.calendar_id
        if not workers or workers.filtered(lambda w: not w.calendar_id):
            calendars |= self.company_id.resource_calendar_id
        return self._pan_leaves().filtered(
            lambda leave: (
                not leave.resource_id
                and (not leave.calendar_id or leave.calendar_id in calendars)
            )
        )

    def _pan_days_off(self):
        """That somebody is off, not why: that is between them and HR."""
        self.ensure_one()
        leaves = self._pan_leaves()
        lines = []
        for leave in self._pan_holidays():
            lines.append(
                self.env._(
                    "%(day)s is a day off: %(name)s.",
                    day=self._pan_leave_days(leave),
                    name=leave.name,
                )
            )
        for worker in self.person_id | self.person_ids:
            users = worker.sudo().partner_id.user_ids
            for leave in leaves.filtered(
                lambda le, u=users: le.resource_id.user_id & u
            ):
                lines.append(
                    self.env._(
                        "%(worker)s is off on %(day)s.",
                        worker=worker.name,
                        day=self._pan_leave_days(leave),
                    )
                )
        return lines

    def _pan_leave_days(self, leave):
        """The day of the leave itself, or the first and the last."""
        calendar = leave.calendar_id or self.company_id.resource_calendar_id
        here = self.with_context(tz=calendar.tz or self.env.user.tz)
        days = [
            format_date(self.env, fields.Date.context_today(here, moment))
            for moment in (leave.date_from, leave.date_to)
        ]
        return " - ".join(dict.fromkeys(days))

    @api.constrains("scheduled_date_start", "scheduled_date_end", "company_id")
    def _check_scheduled_date_calendar_leaves(self):
        """OCA refuses a plan with anybody's day off in it, in any company. A
        holiday of the company is refused; of a person the form warns."""
        for order in self:
            order._pan_refuse_holidays()

    def _pan_refuse_holidays(self, known=()):
        if self.is_closed or self.company_id.fsm_order_allow_schedule_on_leave:
            return
        holidays = self._pan_holidays().filtered(lambda leave: leave not in known)
        if holidays:
            raise ValidationError(
                "\n".join(
                    self.env._(
                        "%(day)s is a holiday: %(name)s",
                        day=self._pan_leave_days(leave),
                        name=leave.name,
                    )
                    for leave in holidays
                )
            )
