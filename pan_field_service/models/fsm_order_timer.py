# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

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
    """

    _inherit = "fsm.order"

    pan_started_at = fields.Datetime(string="Started at", readonly=True, copy=False)
    pan_stopped_at = fields.Datetime(string="Stopped at", readonly=True, copy=False)
    pan_duration = fields.Float(
        string="Time worked",
        readonly=True,
        copy=False,
        help="Hours worked on this order, every Start to Stop added up.",
    )
    pan_timer_running = fields.Boolean(string="Working now", readonly=True, copy=False)
    pan_started_by_id = fields.Many2one(
        "res.users", string="Started by", readonly=True, copy=False
    )
    pan_timesheet_ids = fields.One2many(
        "account.analytic.line", "pan_fsm_order_id", string="Timesheet lines"
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._pan_check_timer_write(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._pan_check_timer_write(vals)
        stage_id = vals.get("stage_id")
        if stage_id and self.env["fsm.stage"].browse(stage_id).is_closed:
            running = self.filtered("pan_timer_running")
            if running:
                running.pan_action_stop()
        return super().write(vals)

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
            vals = {
                "pan_started_at": now,
                "pan_timer_running": True,
                "pan_started_by_id": self.env.uid,
                "date_start": order.date_start or now,
            }
            if order.stage_id.sequence < self.env.ref(STAGE_IN_PROGRESS).sequence:
                vals["stage_id"] = self.env.ref(STAGE_IN_PROGRESS).id
            order.sudo().write(vals)
        return True

    def pan_action_stop(self):
        self.check_access("write")
        now = fields.Datetime.now()
        for order in self:
            if not order.pan_timer_running:
                raise UserError(self.env._("%s is not started.", order.name))
            hours = (now - order.pan_started_at).total_seconds() / 3600
            order.sudo().write(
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
        employee = (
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
        if not employee:
            raise UserError(
                self.env._(
                    "The time of %(user)s cannot go on a timesheet: the user is not linked to an employee of %(company)s. Ask your manager to link it.",
                    user=user.name,
                    company=company.name,
                )
            )
        line = self.env["account.analytic.line"]
        vals = {
            "name": self.env._("Work order %s", self.name),
            "project_id": self._pan_timesheet_project(company).id,
            "employee_id": employee.id,
            "unit_amount": hours,
            "date": fields.Date.context_today(self, stop),
            "pan_fsm_order_id": self.id,
        }
        if "fsm_order_id" in line._fields:  # OCA fieldservice_timesheet
            vals["fsm_order_id"] = self.id
        line.sudo().create(vals)

    def _pan_timesheet_project(self, company):
        """The order's project (OCA fieldservice_project), else the company's
        Field Service project, made the first time it is needed."""
        if "project_id" in self._fields and self.project_id:
            return self.project_id
        xmlid = f"pan_field_service.timesheet_project_company_{company.id}"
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
