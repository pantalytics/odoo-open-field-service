# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from itertools import islice

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

from . import languages
from .fsm_order_signed import OFFICE
from .pan_fsm_repeat import MAKING, PATTERN, RULE
from .repeat_dates import DAYS, days_after, to_local

FIELDS = {f"pan_{name}": name for name in RULE}
TODO = "mail.mail_activity_data_todo"
# A moment belongs to one visit, and so do its photos, its times and its lines.
NOT_REPEATED = {"date", "datetime", "one2many", "binary", "image"}


def _rule(name, **options):
    """A field of the series, to fill in on the order."""
    kind = fields.Boolean if name in DAYS else options.pop("kind")
    return kind(
        compute="_compute_pan_repeat_rule",
        compute_sudo=True,
        readonly=False,
        **options,
    )


class FSMOrder(models.Model):
    """Visits that come back (pan.fsm.repeat).

    The office sets the rhythm on the work order. Saving it changes this visit alone,
    or this one and the later ones (``pan_repeat_update``). What was started, signed or
    closed is no plan any more and never changes with a series. Imported last: what is
    asked of the series is no value of the order.
    """

    _inherit = "fsm.order"

    pan_repeat_id = fields.Many2one(
        "pan.fsm.repeat",
        string="Recurring visit",
        readonly=True,
        copy=False,
        index="btree_not_null",
        ondelete="set null",
    )
    pan_repeat_date = fields.Date(
        string="Day in the series",
        readonly=True,
        copy=False,
        help="The day this visit was made for. It keeps it when it is moved.",
    )
    pan_recurring = fields.Boolean(
        string="Recurring",
        compute="_compute_pan_recurring",
        search="_search_pan_recurring",
        compute_sudo=True,
        readonly=False,
    )
    # As it is saved: the switch can still be set on the form.
    pan_repeat_active = fields.Boolean(
        compute="_compute_pan_repeat_active", compute_sudo=True
    )
    pan_repeat_update = fields.Selection(
        [("this", "This visit"), ("later", "This and later visits")],
        string="Change",
        compute="_compute_pan_repeat_update",
        readonly=False,
    )
    pan_repeat_interval = _rule(
        "repeat_interval", kind=fields.Integer, string="Repeat Every"
    )
    pan_repeat_unit = _rule(
        "repeat_unit",
        kind=fields.Selection,
        string="Unit",
        selection=lambda self: self._pan_choices("repeat_unit"),
    )
    pan_repeat_type = _rule(
        "repeat_type",
        kind=fields.Selection,
        string="Ends",
        selection=lambda self: self._pan_choices("repeat_type"),
    )
    pan_repeat_until = _rule("repeat_until", kind=fields.Date, string="End Date")
    pan_repeat_number = _rule("repeat_number", kind=fields.Integer, string="Visits")
    pan_mon = _rule("mon", string="Mon")
    pan_tue = _rule("tue", string="Tue")
    pan_wed = _rule("wed", string="Wed")
    pan_thu = _rule("thu", string="Thu")
    pan_fri = _rule("fri", string="Fri")
    pan_sat = _rule("sat", string="Sat")
    pan_sun = _rule("sun", string="Sun")
    pan_repeat_next = fields.Char(
        string="Next visits", compute="_compute_pan_repeat_next"
    )
    pan_repeat_count = fields.Integer(
        string="Planned visits", related="pan_repeat_id.visit_count"
    )
    pan_on_holiday = fields.Boolean(
        string="On a holiday",
        compute="_compute_pan_on_holiday",
        search="_search_pan_on_holiday",
        compute_sudo=True,
    )

    # Two jobs that do not see each other: the database does.
    _pan_one_per_day = models.UniqueIndex(
        "(pan_repeat_id, pan_repeat_date) WHERE pan_repeat_id IS NOT NULL",
        "This visit is there already.",
    )

    @api.model
    def _pan_choices(self, name):
        return self.env["pan.fsm.repeat"]._fields[name]._description_selection(self.env)

    @api.depends("pan_repeat_id.active")
    def _compute_pan_recurring(self):
        for order in self:
            order.pan_recurring = order.pan_repeat_id.active

    @api.model
    def _search_pan_recurring(self, operator, value):
        if operator != "in":
            return NotImplemented
        running = self.env["pan.fsm.repeat"].sudo()._search([("active", "=", True)])
        known = Domain("pan_repeat_id", "in", running)
        return known if True in value else ~known

    @api.depends("pan_repeat_id.active")
    def _compute_pan_repeat_active(self):
        for order in self:
            order.pan_repeat_active = order._origin.pan_repeat_id.active

    @api.depends("pan_repeat_id")
    def _compute_pan_repeat_update(self):
        self.pan_repeat_update = "this"

    @api.depends("pan_recurring", "pan_repeat_id")
    def _compute_pan_repeat_rule(self):
        new = self.env["pan.fsm.repeat"].default_get(list(RULE))
        for order in self:
            series = order.pan_repeat_id
            if not series.active and order.pan_recurring:
                series = {**dict.fromkeys(RULE, False), **new, **order._pan_own_day()}
            for name, rule in FIELDS.items():
                order[name] = series[rule]

    def _pan_own_day(self):
        """In a week it comes back on the day that it is on now."""
        start = self.scheduled_date_start
        if not start:
            return {}
        return {DAYS[to_local(start, self._pan_repeat_tz()).weekday()]: True}

    @api.depends("scheduled_date_start", "person_id", "pan_recurring", *FIELDS)
    def _compute_pan_repeat_next(self):
        """Before it is saved; after that the visits themselves are there."""
        for order in self:
            order.pan_repeat_next = False
            start, every = order.scheduled_date_start, order.pan_repeat_interval
            unit = order.pan_repeat_unit
            if (
                order.pan_repeat_active
                or not (order.pan_recurring and start and unit)
                or every < 1
            ):
                continue
            tz = order._pan_repeat_tz()
            first = to_local(start, tz).date()
            yesterday = to_local(fields.Datetime.now(), tz).date() - timedelta(1)
            chosen = [n for n, day in enumerate(DAYS) if order[f"pan_{day}"]]
            days = days_after(first, max(first, yesterday), every, unit, chosen)
            number = 3
            if order.pan_repeat_type == "after":
                number = min(max(order.pan_repeat_number - 1, 0), 3)
            end = order.pan_repeat_type == "until" and order.pan_repeat_until
            days = [day for day in islice(days, number) if not end or day <= end]
            order.pan_repeat_next = order.pan_repeat_id._pan_days_text(days)

    def _pan_repeat_tz(self):
        """Whose nine o'clock it is: the worker's, else the planner's."""
        users = (self.person_id or self.person_ids[:1]).sudo().partner_id.user_ids
        company = self.company_id or self.env.company
        for tz in (
            users[:1].tz,
            self.env.user.tz,
            company.sudo().resource_calendar_id.tz,
        ):
            if tz:
                return tz
        return "UTC"

    @api.depends("scheduled_date_start", "scheduled_date_end", "stage_id")
    def _compute_pan_on_holiday(self):
        for order in self:
            order.pan_on_holiday = not order.is_closed and bool(order._pan_holidays())

    @api.model
    def _search_pan_on_holiday(self, operator, value):
        if operator != "in":
            return NotImplemented
        leaves = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [("resource_id", "=", False), ("date_to", ">", fields.Datetime.now())]
            )
        )
        maybe = Domain.OR(
            Domain("scheduled_date_start", "<=", leave.date_to)
            & Domain("scheduled_date_end", ">=", leave.date_from)
            for leave in leaves
        )
        orders = self.sudo().search(maybe & Domain("is_closed", "=", False))
        ids = orders.filtered("pan_on_holiday").ids
        return Domain("id", "in" if True in value else "not in", ids)

    def _pan_is_only_planned(self):
        """Nobody began, signed or closed it: it may still change with its series."""
        self.ensure_one()
        order = self.sudo()
        return not (
            order.is_closed
            or order._pan_is_signed()
            or order.pan_started_at
            or order.date_start
            or order.pan_duration
            or order.pan_clock_ids
        )

    # What the next visits are a copy of

    @api.model
    def _pan_not_repeated(self):
        """What a copy has and a next visit has not: it is another visit, not for the
        same ticket, nor paid by the same line of a sales order. Another module adds
        what it links to one order."""
        return {
            "company_id",
            "ticket_id",
            "sale_id",
            "sale_line_id",
            "calendar_event_id",
            "reference_ids",
            "fsm_recurring_id",
        }

    def _pan_repeat_values(self):
        """What a copy of the order has, as JSON keeps it."""
        self.ensure_one()
        order = self.sudo().with_context(active_test=False)
        skip, values = self._pan_not_repeated(), {}
        for name, value in order.copy_data()[0].items():
            field = self._fields.get(name)
            if field is None or name in skip or field.type in NOT_REPEATED:
                continue
            if field.type == "many2many":
                value = sorted(order[name].ids)
            values[name] = str(value) if field.type == "html" and value else value
        return values

    # Saving

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_may_repeat(vals_list)
        vals_list = [dict(vals) for vals in vals_list]
        asked = [self._pan_take_asked(vals) for vals in vals_list]
        if any(a.get("pan_recurring") for a in asked):
            new = self.with_context(pan_repeat_quiet=True)
            orders = super(FSMOrder, new).create(vals_list).with_env(self.env)
            for order, repeat in zip(orders, asked, strict=True):
                if repeat.get("pan_recurring"):
                    order._pan_start_series(repeat)
                else:
                    order._pan_tell_workers({})
        else:
            orders = super().create(vals_list)
        if not self.env.su and any(
            order.pan_repeat_id and not repeat.get("pan_recurring")
            for order, repeat in zip(orders.sudo(), asked, strict=True)
        ):
            self._pan_check_may_repeat([{"pan_repeat_id": True}])  # as a default
        return orders

    def write(self, vals):
        self._pan_check_may_repeat([vals])
        asked = self._pan_take_asked(vals := dict(vals))
        if asked and len(self) > 1:
            for order in self:
                order.write({**vals, **asked})
            return True
        if "company_id" in vals:
            # The series stays where it is.
            left = self.sudo().filtered(
                lambda o: o.pan_repeat_id and o.company_id.id != vals["company_id"]
            )
            left.write({"pan_repeat_id": False, "pan_repeat_date": False})
        if asked:
            return self._pan_write_series(vals, asked)
        res = super().write(vals)
        if {"scheduled_date_start", "stage_id"} & set(vals):
            self._pan_other_day_found()
        return res

    @api.model
    def _pan_take_asked(self, vals):
        """What is for the series, out of ``vals``."""
        names = {"pan_recurring", "pan_repeat_update", *FIELDS}
        return {name: vals.pop(name) for name in names & set(vals)}

    @api.model
    def _pan_check_may_repeat(self, vals_list):
        if self.env.su:
            return
        names = set().union(*vals_list)
        if {"pan_repeat_id", "pan_repeat_date"} & names:
            raise AccessError(
                self.env._("Set Recurring on the work order to repeat it.")
            )
        asked = {"pan_recurring", "pan_repeat_update", *FIELDS} & names
        if asked and not self.env.user.has_group(OFFICE):
            raise AccessError(self.env._("Ask the office to repeat this visit."))

    def _pan_write_series(self, vals, asked):
        series = self.pan_repeat_id
        if not series.active:
            res = super().write(vals) if vals else True
            if self and asked.get("pan_recurring"):
                self._pan_start_series(asked)
            return res
        self.check_access("write")
        if not asked.get("pan_recurring", True):
            series._pan_stop()
            return super().write(vals) if vals else True
        repeat = series.sudo()
        repeat._pan_lock()
        rule = {
            FIELDS[name]: value
            for name, value in asked.items()
            if name in FIELDS and not self._pan_is_there(repeat, FIELDS[name], value)
        }
        later = asked.get("pan_repeat_update") == "later"
        if not (rule or later):
            return super().write(vals) if vals else True
        before, workers = self._pan_repeat_values(), self._pan_workers()
        start, visits = self.scheduled_date_start, series._pan_visits_after(self)
        this = self.with_context(pan_repeat_quiet=True) if later else self
        res = super(FSMOrder, this).write(vals) if vals else True
        if later:
            now = self._pan_repeat_values()
            changed = {n: v for n, v in now.items() if v != before.get(n)}
            if changed:
                values = {**(repeat.values or {}), **changed}
                repeat.write(repeat._pan_remember(values))
                visits.with_context(
                    pan_repeat_quiet=True, pan_repeat_making=MAKING
                ).write(repeat._pan_to_write(changed))
            self._pan_move_weekday(repeat, start, rule)
        moved = later and start != self.scheduled_date_start
        if rule:
            repeat.write(rule)
        if rule or moved:
            old_start = start if later else self.scheduled_date_start
            series._pan_replan(self, visits, old_start, bool(PATTERN & set(rule)))
        if later:
            self._pan_tell_series(workers)
        self.invalidate_recordset(["pan_repeat_count"])
        return res

    def _pan_move_weekday(self, repeat, old_start, rule):
        """Every Monday, and this one and the later ones go to Tuesday."""
        start = self.scheduled_date_start
        if repeat.repeat_unit != "week" or set(DAYS) & set(rule):
            return
        if not (start and old_start):
            return
        old, new = (
            DAYS[to_local(day, repeat.tz).weekday()] for day in (old_start, start)
        )
        if old != new and repeat[old]:
            rule.update({old: False, new: True})

    def _pan_start_series(self, asked):
        self.ensure_one()
        if not self.scheduled_date_start:
            raise UserError(
                self.env._("Fill in the scheduled start first: the visits follow it.")
            )
        rule = {FIELDS[name]: value for name, value in asked.items() if name in FIELDS}
        if not set(DAYS) & {name for name, value in rule.items() if value}:
            rule.update(self._pan_own_day())
        tz = self._pan_repeat_tz()
        day = to_local(self.scheduled_date_start, tz).date()
        Repeat = self.env["pan.fsm.repeat"].sudo()
        series = Repeat.create(
            {
                **rule,
                **Repeat._pan_remember(self._pan_repeat_values()),
                "company_id": self.company_id.id,
                "start_at": self.scheduled_date_start,
                "tz": tz,
                "made": 1,
                "made_until": day,
            }
        )
        self.sudo().write({"pan_repeat_id": series.id, "pan_repeat_date": day})
        series._pan_make()
        self._pan_tell_series(self.env["res.partner"])

    # Messages

    def _pan_tell_workers(self, before):
        """Of a series they hear once, not of every visit."""
        if not self.env.context.get("pan_repeat_quiet"):
            return super()._pan_tell_workers(before)

    def _pan_tell_series(self, before):
        """One message for who gets a series, with its first visits."""
        context = self.env.context
        if self.env.su or context.get("tracking_disable") or context.get("import_file"):
            return
        series = self.sudo().pan_repeat_id
        order = self
        if self.is_closed:
            coming = series.order_ids.filtered(lambda o: not o.is_closed)
            order = coming.sorted("scheduled_date_start")[:1].with_env(self.env)
        if not order:
            return
        new = order._pan_workers() - before
        for user in new.user_ids.filtered(lambda u: not u.share) - self.env.user:
            lang = languages.reads(self.env, user.partner_id, order.company_id)
            reader = order.with_context(lang=lang)
            repeat = series.with_context(lang=lang)
            lines = [
                reader.env._(
                    "You have been assigned to work order %s.", order.display_name
                ),
                ", ".join(reader._pan_when_and_where(user)),
                reader.env._(
                    "It comes back. %(rhythm)s, the next visits: %(days)s",
                    rhythm=repeat.rhythm,
                    days=repeat._pan_next_text(),
                ),
            ]
            reader.message_notify(
                partner_ids=user.partner_id.ids,
                subject=reader.env._("Work order %s", order.display_name),
                body=Markup("").join(Markup("<p>%s</p>") % line for line in lines),
                email_layout_xmlid="mail.mail_notification_layout",
            )

    # A visit that falls on a holiday

    def _pan_refuse_holidays(self, known=()):
        """The series goes on: the visit is made, and the planner finds another day."""
        if self.env.context.get("pan_repeat_making") is MAKING:
            return
        return super()._pan_refuse_holidays(known)

    def _pan_ask_another_day(self):
        self._pan_other_day_found()
        for order in self.sudo():
            if order.company_id.fsm_order_allow_schedule_on_leave:
                continue
            for leave in order._pan_holidays()[:1]:
                planner = order.pan_repeat_id.create_uid
                planner = planner.filtered(lambda u: u.active and not u.share)
                lang = languages.reads(
                    self.env, (planner or self.env.user).partner_id, order.company_id
                )
                reader = order.with_context(lang=lang, pan_repeat_making=None)
                reader.activity_schedule(
                    TODO,
                    user_id=(planner or self.env.user).id,
                    summary=reader.env._("Plan another day"),
                    note=reader.env._(
                        "%(day)s is a holiday: %(name)s",
                        day=reader._pan_leave_days(leave),
                        name=leave.name,
                    ),
                )

    def _pan_other_day_found(self):
        """It was moved, or there is no visit any more."""
        orders = self.sudo().filtered("pan_repeat_id")
        asked = orders.activity_search([TODO]) if orders else ()
        for activity in asked:
            order = orders.browse(activity.res_id)
            if order.is_closed or not order.pan_on_holiday:
                activity.unlink()

    # Buttons

    def pan_action_open_series(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Recurring visit"),
            "res_model": "pan.fsm.repeat",
            "res_id": self.pan_repeat_id.id,
            "views": [(False, "form")],
        }

    def pan_action_cancel_visits(self):
        """Cancel Order of a visit that comes back: this one, or the later ones too."""
        self.ensure_one()
        self.check_access("write")
        if not self.pan_repeat_id.active:
            return self.action_cancel()
        return self.env["pan.fsm.repeat.stop"]._pan_open(self.pan_repeat_id, self)
