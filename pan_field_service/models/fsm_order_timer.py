# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

from .fsm_order import STAGE_IN_PROGRESS


class FSMOrder(models.Model):
    """Start and Stop: the time a technician worked on an order.

    An order can be started and stopped more than once (a lunch break, a
    part to fetch). ``pan_duration`` adds the stretches up; OCA's actual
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
    pan_timer_running = fields.Boolean(string="Working now", readonly=True, copy=False)
    pan_started_by_id = fields.Many2one(
        "res.users", string="Started by", readonly=True, copy=False
    )
    pan_timesheet_ids = fields.One2many(
        "account.analytic.line", "pan_fsm_order_id", string="Timesheet lines"
    )

    # Two Starts at the same moment do not see each other: the database does.
    _pan_one_clock_per_user = models.UniqueIndex(
        "(pan_started_by_id) WHERE pan_timer_running",
        "You are still working on another order. Stop it first.",
    )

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
            running = self.filtered("pan_timer_running")
            if running:
                running.pan_action_stop()
        taken = self.browse()
        if {"person_id", "person_ids"} & set(vals):
            taken = self.filtered("pan_timer_running").filtered(
                lambda o: o._pan_starter_is_on_it()
            )
        res = super().write(vals)
        # Who is taken off an order cannot open it any more to press Stop.
        taken.sudo().filtered(lambda o: not o._pan_starter_is_on_it()).pan_action_stop()
        return res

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

    def _pan_starter_is_on_it(self):
        order = self.sudo()
        workers = order.person_id | order.person_ids
        return order.pan_started_by_id in workers.partner_id.user_ids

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

    def pan_action_start(self):
        self.check_access("write")
        now = fields.Datetime.now()
        for order in self:
            if order.is_closed:
                raise UserError(self.env._("%s is closed.", order.name))
            if order.pan_timer_running:
                raise UserError(self.env._("%s is already started.", order.name))
            order._pan_check_can_start()
            vals = {
                "pan_started_at": now,
                "pan_timer_running": True,
                "pan_started_by_id": self.env.uid,
                # Before the first Start this holds the planned time: OCA's office
                # form fills it in from the schedule.
                "date_start": (order.pan_started_at and order.date_start) or now,
            }
            in_progress = self._pan_stage(STAGE_IN_PROGRESS)
            if order.stage_id.sequence < in_progress.sequence:
                vals["stage_id"] = in_progress.id
            order.sudo().write(vals)
        return True

    def _pan_check_can_start(self):
        """Say it now, not at Stop with the customer waiting."""
        busy = self.sudo().search(
            [
                ("pan_started_by_id", "=", self.env.uid),
                ("pan_timer_running", "=", True),
                ("id", "!=", self.id),
            ],
            limit=1,
        )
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
        self.check_access("write")
        now = fields.Datetime.now()
        for order in self:
            if not order.pan_timer_running:
                raise UserError(self.env._("%s is not started.", order.name))
            hours = (now - order.pan_started_at).total_seconds() / 3600
            order.sudo().with_context(pan_clock=True).write(
                {
                    "pan_stopped_at": now,
                    "pan_timer_running": False,
                    "pan_duration": order.pan_duration + hours,
                    "date_end": now,
                }
            )
            if order._pan_timesheets_enabled():
                order._pan_log_timesheet(order.pan_started_at, now, hours)
            order.sudo().pan_started_by_id = False
        return True

    def _pan_timesheets_enabled(self):
        """True when hr_timesheet is installed: it adds the line's project."""
        return "project_id" in self.env["account.analytic.line"]._fields

    def _pan_log_timesheet(self, start, stop, hours):
        self.ensure_one()
        company = self.company_id or self.env.company
        # The one who started the clock, also when the office closes the order.
        user = self.pan_started_by_id or self.env.user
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
        line = self.env["account.analytic.line"]
        vals = {
            "name": self.env._("Work order %s", self.name),
            "project_id": self._pan_timesheet_project(company).id,
            "employee_id": employee.id,
            "unit_amount": hours,
            "date": fields.Date.context_today(self, stop),
            "pan_fsm_order_id": self.id,
            "pan_from_clock": True,
        }
        if "fsm_order_id" in line._fields:  # OCA fieldservice_timesheet
            vals["fsm_order_id"] = self.id
        line.sudo().create(vals)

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
