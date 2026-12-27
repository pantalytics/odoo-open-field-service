# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.pan_appointments.models.booking import OPEN, RAW
from odoo.addons.pan_field_service.models.fsm_order_signed import OFFICE
from odoo.addons.pan_field_service.models.pan_fsm_repeat import MAKING
from odoo.exceptions import UserError
from odoo.tools import format_datetime

WORKERS = {"person_id", "person_ids", "pan_worker_ids"}
TIMES = {"scheduled_date_start", "scheduled_date_end", "scheduled_duration"}


class FSMOrder(models.Model):
    """What the office does with an order that came from a booking, the booking does too.

    The booking tells the customer, with its own mail: they had one from there, with a
    link to move or cancel. So Field Service does not mail the appointment of such an
    order. What the system writes (a sync of the booking itself, an import) goes no further.
    """

    _inherit = "fsm.order"

    pan_booking_ids = fields.One2many(
        "pan.appointment.booking",
        "work_order_id",
        "Appointments",
        readonly=True,
        groups="base.group_user",
    )
    pan_booking_count = fields.Integer(
        "Number of appointments",
        compute="_compute_pan_booking_count",
        groups="base.group_user",
    )

    @api.depends_context("uid")
    @api.depends("pan_booking_ids")
    def _compute_pan_booking_count(self):
        """The one that who looks may see."""
        groups = self.env["pan.appointment.booking"]._read_group(
            [("work_order_id", "in", self.ids)], ["work_order_id"], ["__count"]
        )
        counts = {order.id: count for order, count in groups}
        for order in self:
            order.pan_booking_count = counts.get(order.id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._pan_lock_workers()
        return orders

    def write(self, vals):
        if not (WORKERS | TIMES | {"stage_id"}) & set(vals):
            return super().write(vals)
        workers = {order: order.sudo().person_id for order in self}
        res = super().write(vals)
        for order, worker in workers.items():
            order._pan_booking_follows(worker)
        if (WORKERS | TIMES) & set(vals):
            self._pan_lock_workers()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_pan_appointment(self):
        """The customer would wait for somebody who does not come."""
        for order in self:
            booking = order.sudo().pan_booking_ids
            if booking.state in OPEN and booking._is_coming():
                raise UserError(
                    self.env._(
                        "The customer has an appointment for %s. Cancel the work order or the appointment first.",
                        order.name,
                    )
                )

    def _pan_lock_workers(self):
        """A customer who books one of them at this moment starts again, and sees the order. Not for the
        visits of a series: those are made far ahead, by the hundred."""
        if self.env.context.get("pan_repeat_making") is MAKING:
            return
        now = fields.Datetime.now()
        coming = self.sudo().filtered(
            lambda o: (
                o.scheduled_date_start and not o.is_closed and o._pan_plan_end() > now
            )
        )
        users = (coming.person_id | coming.person_ids).partner_id.user_ids
        if users:
            self.env["pan.appointment.lock"].sudo()._take(
                [f"user-{user.id}" for user in users]
            )

    def _pan_live_booking(self):
        """The booking that this order is the visit of, still to come. After that the order goes its own way:
        a second visit is planned and told in Field Service."""
        if not self:  # an order on a form that is not saved yet
            return self.env["pan.appointment.booking"].sudo()
        self.ensure_one()
        booking = self.sudo().pan_booking_ids.filtered(lambda b: b.state in OPEN)
        return booking if booking and not self._pan_was_begun() else booking.browse()

    def _pan_booking_follows(self, worker):
        """``worker``: who had it before."""
        self.ensure_one()
        order = self.sudo()
        booking = order.pan_booking_ids._as_app().with_context(pan_from_order=RAW)
        if booking.state not in OPEN:
            return
        if order.is_closed:
            if not booking._is_coming():
                return
            if order._pan_is_done():
                # Before its time: no reminder of what was done.
                booking.write({"state": "attended"})
            elif not self.env.su:
                self._pan_check_booking(booking)
                booking._cancel()
            return
        if self.env.su or not self._pan_live_booking():
            return
        values = {}
        start, end = order.scheduled_date_start, order.scheduled_date_end
        if start:
            if not end or end <= start:
                end = start + (booking.stop - booking.start)
            if (start, end) != (booking.start, booking.stop):
                values = {"start": start, "stop": end}
        users = order.person_id.partner_id.user_ids.filtered(lambda u: not u.share)
        if (
            order.person_id != worker
            and users
            and booking.user_id not in users
            and booking.based_on == "users"
        ):
            values["user_id"] = users[0].id
        if values:
            self._pan_check_booking(booking)
            booking.write(values)

    def _pan_check_booking(self, booking):
        """The office plans. A technician only answers for an appointment that is their own."""
        if not self.env.user.has_group(OFFICE):
            booking.sudo(False)._check_handle()

    # What the customer hears

    @api.depends("pan_booking_ids.state")
    def _compute_pan_appointment_news(self):
        super()._compute_pan_appointment_news()
        for order in self:
            if order._origin._pan_live_booking():
                order.pan_appointment_news = False

    def _pan_plan_changed(self):
        own = self.filtered(lambda order: not order._pan_live_booking())
        return super(FSMOrder, own)._pan_plan_changed()

    @api.depends("pan_booking_ids.start", "pan_booking_ids.state")
    def _compute_pan_plan_warning(self):
        """The office took the time off, and the customer still expects somebody."""
        super()._compute_pan_plan_warning()
        for order in self:
            booking = order._origin._pan_live_booking()
            if not booking or booking.start == order.scheduled_date_start:
                continue
            when = format_datetime(self.env, booking.start, dt_format="short")
            line = self.env._("The customer has an appointment on %s.", when)
            order.pan_plan_warning = "\n".join(
                filter(None, [line, order.pan_plan_warning])
            )

    def action_pan_booking(self):
        self.ensure_one()
        booking = self.env["pan.appointment.booking"].search(
            [("work_order_id", "=", self.id)], limit=1
        )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Appointment"),
            "res_model": "pan.appointment.booking",
            "res_id": booking.id,
            "views": [(False, "form")],
        }
