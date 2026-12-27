# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
from datetime import timedelta
from itertools import takewhile

from dateutil.relativedelta import relativedelta
from psycopg2 import OperationalError

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, format_date

from .repeat_dates import DAYS, days_after, to_local, to_utc

_logger = logging.getLogger(__name__)

PATTERN = {"repeat_interval", "repeat_unit", *DAYS}
RULE = (*sorted(PATTERN), "repeat_type", "repeat_until", "repeat_number")
JOB = "pan_field_service.cron_make_visits"


class _Making:
    """An object of ours: a context that comes in over RPC cannot hold it."""

    def __repr__(self):
        return "MAKING"


# The visits of a series are made and moved, also to a holiday.
MAKING = _Making()


class PanFsmRepeat(models.Model):
    """A visit that comes back. Holds the rhythm and what the next visits are a copy of;
    a daily job makes the work orders ahead.

    Everything is counted from ``start_at``, in ``tz``. ``made_until`` is the last day
    that was looked at: what is before it is never made again, whatever happened to the
    order. Written by the order and the job only, as superuser.
    """

    _name = "pan.fsm.repeat"
    _description = "Recurring visit"
    _order = "id desc"

    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, index=True, default=lambda self: self.env.company
    )
    title = fields.Char(string="Subject")
    location_id = fields.Many2one("fsm.location", string="Location")
    customer_id = fields.Many2one(related="location_id.owner_id", string="Customer")
    person_id = fields.Many2one("fsm.person", string="Worker")

    # As project.task.recurrence has them.
    repeat_interval = fields.Integer(string="Repeat Every", default=1, required=True)
    repeat_unit = fields.Selection(
        [("day", "Days"), ("week", "Weeks"), ("month", "Months"), ("year", "Years")],
        string="Unit",
        default="month",
        required=True,
    )
    repeat_type = fields.Selection(
        [
            ("forever", "Forever"),
            ("until", "Until a date"),
            ("after", "Number of visits"),
        ],
        string="Ends",
        default="forever",
        required=True,
    )
    repeat_until = fields.Date(string="End Date")
    repeat_number = fields.Integer(string="Visits", default=1)
    mon = fields.Boolean(string="Mon")
    tue = fields.Boolean(string="Tue")
    wed = fields.Boolean(string="Wed")
    thu = fields.Boolean(string="Thu")
    fri = fields.Boolean(string="Fri")
    sat = fields.Boolean(string="Sat")
    sun = fields.Boolean(string="Sun")
    rhythm = fields.Char(string="Repeats", compute="_compute_rhythm")

    start_at = fields.Datetime(string="First visit", readonly=True)
    tz = fields.Char(string="Time zone", readonly=True)
    made_until = fields.Date(readonly=True)
    made = fields.Integer(string="Visits made", readonly=True)
    values = fields.Json(readonly=True, groups=fields.NO_ACCESS)
    problem = fields.Char(readonly=True, copy=False)

    order_ids = fields.One2many(
        "fsm.order", "pan_repeat_id", string="Work orders", readonly=True
    )
    visit_count = fields.Integer(
        string="Planned visits", compute="_compute_visits", compute_sudo=True
    )
    next_visit = fields.Datetime(compute="_compute_visits", compute_sudo=True)

    @api.constrains("repeat_interval", "repeat_type", "repeat_until", "repeat_number")
    def _check_rule(self):
        for series in self:
            if series.repeat_interval < 1:
                raise ValidationError(self.env._("Repeat every 1 or more."))
            if series.repeat_type == "until" and not series.repeat_until:
                raise ValidationError(self.env._("Fill in the end date."))
            if series.repeat_type == "after" and series.repeat_number < 1:
                raise ValidationError(self.env._("Fill in the number of visits."))

    @api.depends("title", "location_id")
    def _compute_display_name(self):
        for series in self:
            name = series.title or series.sudo().location_id.display_name
            series.display_name = name or self.env._("Recurring visit")

    @api.depends_context("lang")
    @api.depends(*sorted(PATTERN))
    def _compute_rhythm(self):
        _ = self.env._
        texts = {
            "day": (_("Every day"), _("Every %s days")),
            "week": (_("Every week"), _("Every %s weeks")),
            "month": (_("Every month"), _("Every %s months")),
            "year": (_("Every year"), _("Every %s years")),
        }
        labels = self.fields_get(DAYS, ["string"])
        for series in self:
            one, more = texts[series.repeat_unit or "month"]
            number = series.repeat_interval
            text = one if number == 1 else more.replace("%s", str(number))
            days = [labels[day]["string"] for day in DAYS if series[day]]
            if series.repeat_unit == "week" and days:
                text = f"{text}: {', '.join(days)}"
            series.rhythm = text

    @api.depends("order_ids.scheduled_date_start", "order_ids.stage_id")
    def _compute_visits(self):
        coming = self.env["fsm.order"]._read_group(
            [
                ("pan_repeat_id", "in", self.ids),
                ("is_closed", "=", False),
                ("scheduled_date_start", ">=", fields.Datetime.now()),
            ],
            ["pan_repeat_id"],
            ["__count", "scheduled_date_start:min"],
        )
        found = {series.id: (number, first) for series, number, first in coming}
        for series in self:
            number, first = found.get(series.id, (0, False))
            series.visit_count, series.next_visit = number, first

    # The daily job

    @api.model
    def _pan_setup_job(self):
        """Once per installation, for a new database and for one in use: a job that
        somebody deleted does not come back."""
        params = self.env["ir.config_parameter"].sudo()
        model = str(self.env["ir.model"]._get(self._name).id)
        if params.get_param(JOB) == model:
            return
        params.set_param(JOB, model)
        job = self.env.ref(JOB, raise_if_not_found=False)
        if job:
            return
        job = (
            self.env["ir.cron"]
            .sudo()
            .create(
                {
                    "name": "Field Service: make recurring visits",
                    "model_id": int(model),
                    "state": "code",
                    "code": "model._cron_make_visits()",
                    "interval_number": 1,
                    "interval_type": "days",
                    "user_id": self.env.ref("base.user_root").id,
                }
            )
        )
        self.env["ir.model.data"].sudo()._update_xmlids(
            [{"xml_id": JOB, "record": job, "noupdate": True}]
        )

    @api.model
    def _cron_make_visits(self):
        """Each series on its own: one that goes wrong stops no other."""
        every, cron = self.search([], order="id"), self.env["ir.cron"]
        cron._commit_progress(remaining=len(every))
        for series in every:
            series._pan_make_alone()
            if not cron._commit_progress(1):
                break

    def _pan_make_alone(self):
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                # Another job, or a planner, has it at this moment.
                if not self.try_lock_for_update(allow_referencing=True):
                    return
                self._pan_make()
                if self.problem:
                    self.problem = False
        except OperationalError:
            _logger.info("Recurring visit %s was changed meanwhile", self.id)
        except Exception as error:
            _logger.warning("No visits of recurring visit %s", self.id, exc_info=True)
            told = str(error) if isinstance(error, UserError) else type(error).__name__
            self.problem = self.env._("The next visits were not made: %s", told)

    def _pan_lock(self):
        """Who comes second waits, and Odoo then does it again on what is there."""
        self.flush_recordset()
        self.env.cr.execute(
            SQL(
                "SELECT id FROM pan_fsm_repeat WHERE id IN %s FOR NO KEY UPDATE",
                tuple(self.ids),
            )
        )

    def _pan_make(self):
        """The visits up to as far ahead as the company plans."""
        self.ensure_one()
        if not self.active or not (self.start_at or self._pan_start_from_orders()):
            return self.env["fsm.order"]
        there = set(self.order_ids.mapped("pan_repeat_date"))
        days = self._pan_days(self.made_until, self._pan_room(), there)
        visits = self._pan_create_visits(days)
        if not days and self._pan_is_over():
            self.active = False
        return visits

    def _pan_start_from_orders(self):
        """A series from another system comes with its orders and its rhythm only. It
        goes on after the last one."""
        orders = self.order_ids.filtered("scheduled_date_start")
        orders = orders.sorted("scheduled_date_start")
        if not orders:
            return False
        last = orders[-1]
        tz = last._pan_repeat_tz()
        for order in orders - orders.filtered("pan_repeat_date"):
            day = to_local(order.scheduled_date_start, tz).date()
            if day not in self.order_ids.mapped("pan_repeat_date"):
                order.pan_repeat_date = day
        self.write(
            {
                "company_id": last.company_id.id,
                "start_at": last.scheduled_date_start,
                "tz": tz,
                "made": len(self.order_ids),
                "made_until": to_local(last.scheduled_date_start, tz).date(),
                **self._pan_remember(last._pan_repeat_values()),
            }
        )
        return True

    # Which days

    def _pan_today(self):
        return to_local(fields.Datetime.now(), self.tz).date()

    def _pan_horizon(self):
        months = max(self.company_id.pan_repeat_ahead, 1)
        return self._pan_today() + relativedelta(months=months)

    def _pan_room(self):
        """How many visits may still come, None for any."""
        return self.repeat_number - self.made if self.repeat_type == "after" else None

    def _pan_every_day(self, after):
        """The days of the rhythm after that day, up to the end date."""
        first = to_local(self.start_at, self.tz).date()
        weekdays = [n for n, day in enumerate(DAYS) if self[day]]
        interval, unit = self.repeat_interval, self.repeat_unit
        for day in days_after(first, after, interval, unit, weekdays):
            if self.repeat_type == "until" and day > self.repeat_until:
                return
            yield day

    def _pan_days(self, after, room, there=(), horizon=None):
        """What is to be made. Nothing in the past: a series that starts from an old
        order, or a job that did not run, makes no work of last month."""
        horizon = horizon or self._pan_horizon()
        after, now = max(after, self._pan_today() - timedelta(1)), fields.Datetime.now()
        days = []
        for day in self._pan_every_day(after):
            if day > horizon or (room is not None and len(days) >= room):
                break
            if day not in there and self._pan_start_on(day) > now:
                days.append(day)
        return days

    def _pan_is_over(self):
        if self.made_until >= self._pan_today():
            return False
        room = self._pan_room()
        if room is not None and room <= 0:
            return True
        yesterday = self._pan_today() - timedelta(1)
        return next(self._pan_every_day(yesterday), None) is None

    def _pan_start_on(self, day):
        return to_utc(day, to_local(self.start_at, self.tz).time(), self.tz)

    # What a visit is made of

    @api.model
    def _pan_remember(self, values):
        """``values`` of an order, and what the list shows of them."""
        return {
            "values": values,
            "title": values.get("pan_title"),
            "location_id": values.get("location_id"),
            "person_id": values.get("person_id"),
        }

    @api.model
    def _pan_to_write(self, values):
        """Without what was archived or deleted since: a visit without a worker is one
        for the planner."""
        Order, vals = self.env["fsm.order"], {}
        for name, value in values.items():
            field = Order._fields.get(name)
            if field is None or not field.store:
                continue  # of a module that is gone
            if field.type in ("many2one", "many2many"):
                records = self.env[field.comodel_name].browse(value or []).exists()
                if records._active_name and not field.required:
                    records = records.filtered(records._active_name)
                if field.type == "many2many":
                    value = [Command.set(records.ids)]
                elif not records and field.required:
                    continue
                else:
                    value = records.id
            vals[name] = value
        return vals

    def _pan_create_visits(self, days):
        """As the planner who started the series: a technician who can't do it answers
        to them. As superuser, on what was read from an order they could write."""
        planner = self.create_uid.filtered(lambda u: u.active and not u.share)
        planner = planner or self.env.user
        Order = self.env["fsm.order"].with_user(planner).sudo()
        Order = Order.with_context(
            {
                "allowed_company_ids": self.company_id.ids,
                "lang": planner.lang,
                "tz": planner.tz,
                "pan_repeat_making": MAKING,
            }
        )
        vals = self._pan_to_write(self.values or {}) if days else {}
        visits = Order.create(
            [
                {
                    **vals,
                    "company_id": self.company_id.id,
                    "pan_repeat_id": self.id,
                    "pan_repeat_date": day,
                    "scheduled_date_start": start,
                    "request_early": start,
                }
                for day, start in ((day, self._pan_start_on(day)) for day in days)
            ]
        )
        if days:
            self.made += len(days)
            self.made_until = max(self.made_until, days[-1])
        visits._pan_ask_another_day()
        return visits.with_env(self.env)

    # Changes

    def _pan_visits_after(self, order=None):
        """What is still only a plan: to come, and not started, signed or closed."""
        self.ensure_one()
        domain = Domain("pan_repeat_id", "=", self.id)
        after = self._pan_today() - timedelta(1)
        if order:
            after = max(after, self._pan_day_of(order))
        visits = self.env["fsm.order"].search(
            domain & Domain("pan_repeat_date", ">", after), order="pan_repeat_date"
        )
        now = fields.Datetime.now()
        return visits.filtered(
            lambda v: (
                v != order
                and v._pan_is_only_planned()
                and (not v.scheduled_date_start or v.scheduled_date_start > now)
            )
        )

    def _pan_day_of(self, order):
        """The day in the series that an order is for, wherever it was moved to."""
        start = order.scheduled_date_start
        moved = start and to_local(start, self.tz).date()
        return order.pan_repeat_date or moved or self._pan_today()

    def _pan_replan(self, order, visits, old_start, pattern):
        """Another rhythm, end or time, from this order on. ``visits``: those after it
        that may change; ``pattern``: the days change, not only the end. A visit whose
        day stays is kept; the others go to the new days, what is left is cancelled."""
        self.ensure_one()
        repeat, start = self.sudo(), order.scheduled_date_start
        moved = bool(old_start and start and old_start != start)
        day = self._pan_day_of(order)
        others = repeat.order_ids - visits.sudo() - order.sudo()
        there = set(others.mapped("pan_repeat_date")) - {False}
        planned = {visit: visit.pan_repeat_date for visit in visits}
        fresh = moved or pattern
        if fresh and start:
            here = to_local(start, self.tz)
            same_day = moved and to_local(old_start, self.tz).date() == here.date()
            if same_day and not pattern:
                first = to_local(self.start_at, self.tz).date()
                repeat.start_at = to_utc(first, here.time(), self.tz)
            else:
                repeat.start_at = start
                day = here.date()
        last = max([self._pan_horizon(), self.made_until, *planned.values()])
        if not fresh:
            # Deleted ones do not come back because the end changes.
            made = takewhile(lambda d: d <= self.made_until, self._pan_every_day(day))
            there |= set(made) - set(planned.values())
        room = self._pan_room()
        room = None if room is None else max(room + len(visits), 0)
        days = self._pan_days(day, room, there | {day}, horizon=last)
        keep = visits.filtered(lambda v: planned[v] in days)
        free = [d for d in days if d not in {planned[v] for v in keep}]
        making = (visits - keep).with_context(pan_repeat_making=MAKING)
        # Their days first: two of one day are refused, also for a moment.
        making.sudo().pan_repeat_date = False
        if order.pan_repeat_date != day:
            order.sudo().pan_repeat_date = False if day in there else day
        self.env.flush_all()
        for visit, new_day in zip(making, free, strict=False):
            visit.sudo().pan_repeat_date = new_day
            visit.scheduled_date_start = self._pan_start_on(new_day)
        for visit in keep.with_context(pan_repeat_making=MAKING) if fresh else ():
            if visit.scheduled_date_start != self._pan_start_on(planned[visit]):
                visit.scheduled_date_start = self._pan_start_on(planned[visit])
        too_many = making[len(free) :]
        if too_many:
            too_many.action_cancel()
            repeat.made -= len(too_many)
        if fresh or too_many:
            repeat.made_until = max([day, *days])
        repeat._pan_create_visits(free[len(making) :])
        (keep | making[: len(free)])._pan_ask_another_day()

    def _pan_stop(self, cancel=False, order=None):
        """No more visits. ``cancel``: also not those that are planned, after ``order``
        when there is one."""
        self.ensure_one()
        self.sudo()._pan_lock()
        visits = self._pan_visits_after(order) if cancel else self.order_ids.browse()
        if visits:
            visits.action_cancel()
        self.sudo().active = False

    def pan_action_stop(self):
        self.ensure_one()
        self._pan_check_planner()
        return self.env["pan.fsm.repeat.stop"]._pan_open(self)

    def _pan_check_planner(self):
        self.check_access("read")
        self.env["fsm.order"].check_access("create")

    def _pan_next_text(self, number=3):
        """The first visits after now, for a message."""
        visits = self.sudo().order_ids.filtered(
            lambda o: (
                not o.is_closed
                and o.scheduled_date_start
                and o.scheduled_date_start > fields.Datetime.now()
            )
        )
        starts = sorted(visits.mapped("scheduled_date_start"))[:number]
        return self._pan_days_text([to_local(s, self.tz).date() for s in starts])

    @api.model
    def _pan_days_text(self, days):
        return " · ".join(format_date(self.env, day) for day in days)
