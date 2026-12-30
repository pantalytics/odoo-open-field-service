# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

CLOCK_FIELDS = ("pan_fsm_order_id", "pan_from_clock")
# Of a line that is on a signed order. Billing it writes others.
SIGNED = {"unit_amount", "date", "employee_id", "user_id", "product_uom_id"}


class AccountAnalyticLine(models.Model):
    """A timesheet line that Stop made is part of the order's Time worked:
    corrected or deleted in Timesheets, Time worked follows."""

    _inherit = "account.analytic.line"

    pan_fsm_order_id = fields.Many2one(
        "fsm.order",
        string="Work order",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
    )
    # Not every line of an order is in its Time worked: a migrated order also
    # has the hours of before.
    pan_from_clock = fields.Boolean(
        string="Recorded by Start and Stop", readonly=True, copy=False
    )

    def _pan_refuse_clock_fields(self):
        raise AccessError(
            self.env._("Only Start and Stop put a timesheet line on a work order.")
        )

    @api.model_create_multi
    def create(self, vals_list):
        """Stop writes these fields as superuser, and nobody else does: they
        put hours on an order, also on one the user cannot see."""
        for vals in vals_list:
            for name in CLOCK_FIELDS:
                if vals.get(name) and not self.env.su:
                    self._pan_refuse_clock_fields()
                # Not from a default in the context either.
                vals.setdefault(name, False)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and any(name in vals for name in CLOCK_FIELDS):
            self._pan_refuse_clock_fields()
        if SIGNED & set(vals):
            self._pan_check_not_signed_off()
        lines = self.sudo().filtered("pan_from_clock")
        if not lines and not vals.get("pan_from_clock"):
            return super().write(vals)
        lines = self.sudo()
        before = lines._pan_clock_hours()
        invoiced = lines._pan_kept_from_sales_orders()
        res = super().write(vals)
        lines._pan_update_time_worked(before)
        invoiced._pan_keep_from_sales_orders()
        return res

    def _pan_check_not_signed_off(self):
        """Who approves everybody's timesheets is the office here."""
        orders = self.sudo().filtered("pan_from_clock").pan_fsm_order_id
        if orders:
            approver = "hr_timesheet.group_hr_timesheet_approver"
            office = self.env.user.has_group(approver)
            orders.with_env(self.env)._pan_check_not_signed_off(office=office)

    def unlink(self):
        self._pan_check_not_signed_off()
        lines = self.sudo()
        before = lines._pan_clock_hours()
        res = super().unlink()
        lines.browse()._pan_update_time_worked(before)
        return res

    def _pan_clock_hours(self):
        """The hours of these lines per order."""
        hours = defaultdict(float)
        for line in self.filtered("pan_from_clock"):
            if line.pan_fsm_order_id:
                hours[line.pan_fsm_order_id] += line.unit_amount
        return hours

    def _pan_update_time_worked(self, before):
        after = self._pan_clock_hours()
        for order in before.keys() | after.keys():
            change = after.get(order, 0) - before.get(order, 0)
            if not float_compare(change, 0, precision_digits=6):
                continue
            # Never below the lines: an order from before the two were one
            # number may have had less.
            lines = order.pan_timesheet_ids.filtered("pan_from_clock")
            hours = max(
                order.pan_duration + change, sum(lines.mapped("unit_amount")), 0
            )
            order.with_context(pan_clock=True).pan_duration = hours

    def _pan_on_sales_order(self):
        """Whether a sales order bills this line, or has: Sales Timesheets
        keeps the invoice on it, also after the order was cancelled."""
        self.ensure_one()
        if "so_line" not in self._fields:
            return False
        if self.so_line and self.so_line.state != "cancel":
            return True
        return "timesheet_invoice_id" in self._fields and not self._is_not_billed()

    def _pan_kept_from_sales_orders(self):
        """The lines that Create invoice billed."""
        if "is_so_line_edited" not in self._fields:
            return self.browse()
        return self.filtered(
            lambda line: (
                line.pan_from_clock
                and line.is_so_line_edited
                and not line._pan_on_sales_order()
                and line.pan_fsm_order_id._pan_invoiced()[0]
            )
        )

    def _pan_keep_from_sales_orders(self):
        """An hour on an invoice of the work order does not go on a sales
        order as well."""
        for line in self:
            order = line.pan_fsm_order_id
            if line._pan_on_sales_order():
                rest = sum(
                    order._pan_clock_lines(on_sales_order=True).mapped("unit_amount")
                )
                free = order.pan_duration - rest
                invoiced = order._pan_invoiced()[0]
                if float_compare(free, invoiced, precision_digits=2) < 0:
                    raise UserError(
                        self.env._(
                            "The hours of work order %s are on its own invoice. Credit that before you put them on a sales order.",
                            order.name,
                        )
                    )
            elif not line.is_so_line_edited:
                # Sales Timesheets resets this for a project that is not billed.
                line.is_so_line_edited = True
