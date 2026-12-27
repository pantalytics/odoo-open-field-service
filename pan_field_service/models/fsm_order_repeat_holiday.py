# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.fields import Domain

from . import languages
from .pan_fsm_repeat import MAKING

TODO = "mail.mail_activity_data_todo"


class FSMOrder(models.Model):
    """A visit of a series that falls on a holiday."""

    _inherit = "fsm.order"

    pan_on_holiday = fields.Boolean(
        string="On a holiday",
        compute="_compute_pan_on_holiday",
        search="_search_pan_on_holiday",
        compute_sudo=True,
    )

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
