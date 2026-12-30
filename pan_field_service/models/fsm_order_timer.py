# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare, format_date, format_datetime

from .fsm_order import STAGE_IN_PROGRESS

# A clock that ran longer than anybody works in one go was forgotten.
FORGOTTEN_AFTER = 12
FORGOTTEN_AFTER_MIDNIGHT = 6


class FSMOrder(models.Model):
    """Start and Stop: the time a technician worked on an order.

    An order can be started and stopped more than once (a lunch break, a
    part to fetch), and by more than one person at a time: each has a clock
    (pan.fsm.clock). ``pan_duration`` adds all the stretches up; OCA's actual
    start and end (``date_start``, ``date_end``) hold the first start and
    the last stop. With ``hr_timesheet`` installed, every Stop also writes
    a timesheet line for the technician.

    The clock is the only writer of its fields: a technician cannot write
    hours onto an order (they are invoiced as they stand), and an order that
    closes any other way than Finish (OCA's Complete, Cancel, a drag on the
    kanban) stops a running clock first.

    Time worked and the timesheet lines are one number: a dispatcher who
    corrects the first corrects the line, and a correction in Timesheets
    comes back here (account_analytic_line.py).
    """

    _inherit = "fsm.order"

    pan_started_at = fields.Datetime(string="Started at", readonly=True, copy=False)
    pan_stopped_at = fields.Datetime(string="Stopped at", readonly=True, copy=False)
    pan_duration = fields.Float(
        string="Time worked",
        readonly=True,
        copy=False,
        help="Hours worked on this order, every Start to Stop added up, as corrected here or in Timesheets.",
    )
    pan_timer_running = fields.Boolean(
        string="Clock running", readonly=True, copy=False
    )
    pan_started_by_id = fields.Many2one(
        "res.users", string="Started by", readonly=True, copy=False
    )
    pan_timesheet_ids = fields.One2many(
        "account.analytic.line", "pan_fsm_order_id", string="Timesheet lines"
    )

    pan_clock_ids = fields.One2many("pan.fsm.clock", "order_id", readonly=True)
    pan_my_clock = fields.Boolean(compute="_compute_pan_my_clock")
    pan_working_names = fields.Char(
        string="Working now", compute="_compute_pan_my_clock"
    )

    @api.depends_context("uid")
    @api.depends("pan_timer_running", "pan_clock_ids.user_id")
    def _compute_pan_my_clock(self):
        for order in self:
            users = order.sudo().pan_clock_ids.user_id
            order.pan_my_clock = self.env.user in users
            order.pan_working_names = ", ".join(users.mapped("name"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._pan_check_timer_write(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._pan_check_timer_write(vals)
        # The context alone says nothing: anybody can send one.
        by_clock = self.env.su and self.env.context.get("pan_clock")
        if "pan_duration" in vals and not by_clock:
            vals = dict(vals)
            hours = vals.pop("pan_duration") or 0
            for order in self:
                order._pan_correct_time(hours)
        stage_id = vals.get("stage_id")
        if stage_id and self.env["fsm.stage"].browse(stage_id).is_closed:
            clocks = self.sudo().pan_clock_ids
            clocks._pan_tell_it_stopped("closed")
            self.filtered("pan_timer_running")._pan_stop_clocks()
        workers = self.env["pan.fsm.clock"].sudo()
        if {"person_id", "person_ids"} & set(vals):
            workers = self.sudo().pan_clock_ids._pan_is_on_order()
        res = super().write(vals)
        # Who is taken off an order cannot open it any more to press Stop.
        (workers - workers._pan_is_on_order())._pan_taken_off()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_with_hours(self):
        """Back with the planner it is New again, and its hours are still work."""
        for order in self.sudo():
            hours = order.pan_duration or order.pan_clock_ids
            if hours or order.pan_timesheet_ids.filtered("pan_from_clock"):
                raise UserError(
                    self.env._(
                        "There are hours on %s. Cancel it instead of deleting it.",
                        order.name,
                    )
                )

    def _pan_correct_time(self, hours):
        """The office fills in Time worked. With one timesheet line of the
        clock that line is corrected; of several nobody can tell which."""
        order = self.sudo().with_context(pan_clock=True)
        lines = order.pan_timesheet_ids.filtered("pan_from_clock")
        worked, logged = order.pan_duration, sum(lines.mapped("unit_amount"))
        if not float_compare(hours, worked, precision_digits=6):
            return
        if lines and not logged <= hours <= worked:
            # Less than the lines, or more: hours without a line come off first.
            if len(lines) > 1:
                raise UserError(
                    self.env._(
                        "The time on %s is on several timesheet lines. Correct the right one in Timesheets, and Time worked follows.",
                        self.name,
                    )
                )
            without_line = max(worked - logged, 0) if hours > worked else 0
            lines.unit_amount = hours - without_line
        order.pan_duration = hours

    def _pan_check_timer_write(self, vals):
        """Only Start and Stop (which write as superuser) set the clock."""
        if self.env.su or not set(vals) & self._pan_timer_fields():
            return
        if self.env.user.has_group("fieldservice.group_fsm_dispatcher"):
            return
        raise AccessError(
            self.env._("The time on a work order is set by Start and Stop only.")
        )

    @api.model
    def _pan_timer_fields(self):
        fields_ = {
            "pan_started_at",
            "pan_stopped_at",
            "pan_duration",
            "pan_timer_running",
            "pan_started_by_id",
        }
        # OCA's own users edit the actual start and end on the office form;
        # a technician only through the clock.
        if not self.env.user.has_group("fieldservice.group_fsm_user_own"):
            fields_ |= {"date_start", "date_end"}
        return fields_

    @api.model
    def _pan_moment(self):
        """When a button was pressed. For another module: that can be earlier than
        when the server heard of it."""
        return fields.Datetime.now()

    def _pan_worked(self, user, start, stop):
        """For another module: ``user`` worked on this order from start to stop."""

    def pan_action_start(self):
        self.check_access("write")
        now = self._pan_moment()
        for order in self:
            if order.is_closed:
                raise UserError(self.env._("%s is closed.", order.name))
            if order.pan_my_clock:
                continue  # the answer to the first Start got lost
            # The time is on what they signed.
            order._pan_check_not_signed_off()
            order._pan_check_can_start()
            vals = {
                # Before the first Start this holds the planned time: it was
                # filled in from the schedule. A second visit has an end already.
                "date_start": (
                    (order.pan_started_at or order.date_end) and order.date_start
                )
                or now,
            }
            if not order.pan_timer_running:
                vals |= {
                    "pan_started_at": now,
                    "pan_timer_running": True,
                    "pan_started_by_id": self.env.uid,
                }
            in_progress = self._pan_stage(STAGE_IN_PROGRESS)
            if order.stage_id.sequence < in_progress.sequence:
                vals["stage_id"] = in_progress.id
            self.env["pan.fsm.clock"].sudo().create(
                {"order_id": order.id, "user_id": self.env.uid, "started_at": now}
            )
            order.sudo().write(vals)
        return True

    def _pan_check_can_start(self):
        """Say it now, not at Stop with the customer waiting."""
        clock = self.env["pan.fsm.clock"].sudo()
        busy = clock.search([("user_id", "=", self.env.uid)], limit=1).order_id
        if busy:
            raise UserError(
                self.env._(
                    "You are still working on %s. Stop it first.", busy.display_name
                )
            )
        company = self.company_id or self.env.company
        if self._pan_timesheets_enabled() and not self._pan_employee(
            self.env.user, company
        ):
            raise UserError(
                self.env._(
                    "The time of %(user)s cannot go on a timesheet: the user is not linked to an employee of %(company)s. Ask your manager to link it.",
                    user=self.env.user.name,
                    company=company.name,
                )
            )

    def _pan_employee(self, user, company):
        return (
            self.env["hr.employee"]
            .sudo()
            .search(
                [
                    ("user_id", "=", user.id),
                    ("company_id", "in", (company.id, False)),
                ],
                limit=1,
            )
        )

    def pan_action_stop(self):
        """The clock of the user; the office, without one, stops everybody's."""
        self.check_access("write")
        said = None
        for order in self:
            clocks = order.sudo().pan_clock_ids
            own = clocks.filtered(lambda c: c.user_id == self.env.user)
            office = self.env.su or self.env.user.has_group(
                "fieldservice.group_fsm_dispatcher"
            )
            if own and len(self) == 1 and own._pan_is_forgotten():
                return order._pan_open_finish(self.env._("Stop"))
            if not own and not (office and clocks):
                if order.is_closed:
                    text = self.env._(
                        "%s was closed, and your clock stopped then.", order.name
                    )
                else:
                    text = self.env._("%s is not started.", order.name)
                said = self._pan_say(text)
                continue
            order._pan_stop_clocks(own or clocks)
        return said or True

    @api.model
    def _pan_say(self, message, kind="warning", after=None):
        """Not an error: after one the screen keeps the button that was
        pressed, and here what it shows is old. This reads it again."""
        after = after or {"type": "ir.actions.act_window_close"}
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"type": kind, "message": message, "next": after},
        }

    def _pan_stop_clocks(self, clocks=None, at=None):
        """Turn running clocks into Time worked and timesheet lines.

        A forgotten one, stopped by somebody who cannot say when the work
        ended (``at``), adds no time: a week on the invoice is worse."""
        known, at = bool(at), at or self._pan_moment()
        for order in self.sudo().with_context(pan_clock=True):
            stopping = order.pan_clock_ids
            if clocks is not None:
                stopping &= clocks.sudo()
            for clock in stopping:
                user, start = clock.user_id, clock.started_at
                hours = max((at - start).total_seconds() / 3600, 0)
                forgotten = not known and clock._pan_is_forgotten()
                clock.unlink()
                others = order.pan_clock_ids
                vals = {
                    "pan_timer_running": bool(others),
                    "pan_started_by_id": others[:1].user_id.id,
                }
                if others:
                    vals["pan_started_at"] = others[0].started_at
                if not forgotten:
                    vals |= {
                        "pan_stopped_at": at,
                        "pan_duration": order.pan_duration + hours,
                        "date_end": at,
                    }
                order.write(vals)
                if forgotten:
                    order._pan_note_forgotten(user, start)
                    continue
                order._pan_worked(user, start, at)
                if order._pan_timesheets_enabled():
                    order._pan_log_timesheet(user, start, hours)

    def _pan_note_forgotten(self, user, start):
        self.ensure_one()
        self._pan_note(
            self.env._(
                "%(user)s forgot to press Stop after %(start)s. That time is not on the order: fill in Time worked.",
                user=user.name,
                start=self._pan_format(start, user),
            )
        )

    def _pan_format(self, moment, user=None):
        tz = self.env.user.tz or (user and user.tz)
        return format_datetime(self.env, moment, tz=tz) if moment else ""

    def _pan_timesheets_enabled(self):
        """True when hr_timesheet is installed: it adds the line's project."""
        return "project_id" in self.env["account.analytic.line"]._fields

    def _pan_log_timesheet(self, user, start, hours):
        """On who started the clock, also when the office closes the order, and
        on the day they started: a night shift is not work of the next day."""
        self.ensure_one()
        company = self.company_id or self.env.company
        employee = self._pan_employee(user, company)
        if not employee:  # unlinked after Start: the time is on the order
            self.sudo().message_post(
                body=self.env._(
                    "No timesheet line was made: %s is not linked to an employee any more.",
                    user.name,
                ),
                subtype_xmlid="mail.mt_note",
            )
            return
        date = self._pan_open_day(user, employee, start)
        if not date:
            return
        line = self.env["account.analytic.line"]
        vals = {
            "name": self.env._("Work order %s", self.name),
            "project_id": self._pan_timesheet_project(company).id,
            "employee_id": employee.id,
            "unit_amount": hours,
            "date": date,
            "pan_fsm_order_id": self.id,
            "pan_from_clock": True,
        }
        if "fsm_order_id" in line._fields:  # OCA fieldservice_timesheet
            vals["fsm_order_id"] = self.id
        line.sudo().create(vals)

    def _pan_open_day(self, user, employee, start):
        """The day of the start. Open Timesheets can have approved it meanwhile: Stop
        then takes the nearest day that is open, and the order says so."""
        day = self._pan_local_date(user, start)
        approval = self.env.get("pan.timesheet.approval")
        if approval is None:
            return day
        today = self._pan_local_date(user, fields.Datetime.now())
        open_day = approval.sudo()._get_open_day(employee.sudo(), day, today)
        if open_day == day:
            return day
        if open_day:
            text = self.env._(
                "The hours of %(day)s are on %(other)s: that day was approved already.",
                day=format_date(self.env, day),
                other=format_date(self.env, open_day),
            )
        else:
            text = self.env._(
                "No timesheet line was made: the hours of %(name)s are approved up to %(day)s.",
                name=user.name,
                day=format_date(self.env, max(day, today)),
            )
        self.sudo().message_post(body=text, subtype_xmlid="mail.mt_note")
        return open_day

    @api.model
    def _pan_local_date(self, user, moment):
        here = self.with_context(tz=user.tz) if user.tz else self
        return fields.Date.context_today(here, moment)

    def _pan_timesheet_project(self, company):
        """The order's project (OCA fieldservice_project), else the company's
        Field Service project, made the first time it is needed.

        A project that takes no timesheets, or has no analytic account to book
        them on, is passed over: a technician could not press Stop."""
        if "project_id" in self._fields:
            project = self.sudo().project_id
            if project.allow_timesheets and project.account_id:
                return project
        # Not under this module's name: uninstalling would delete the hours.
        xmlid = f"__pan_field_service__.timesheet_project_company_{company.id}"
        project = self.env.ref(xmlid, raise_if_not_found=False)
        if project:
            return project
        project = (
            self.env["project.project"]
            .sudo()
            .create(
                {
                    "name": self.env._("Field Service"),
                    "allow_timesheets": True,
                    "company_id": company.id,
                }
            )
        )
        self.env["ir.model.data"].sudo()._update_xmlids(
            [{"xml_id": xmlid, "record": project, "noupdate": True}]
        )
        return project
