# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.pan_appointments.models.booking import OPEN, RAW
from odoo.addons.pan_field_service.models import languages
from odoo.addons.pan_field_service.models.fsm_order_signed import OFFICE
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import clean_context

# With one of these it is an appointment, and not a wish or something that is off.
MADE = ("booked", "attended")
FIELD_SERVICE = "fieldservice.group_fsm_user_own,pan_field_service.group_technician"
OURS = {"work_order_id", "had_work_order"}


class AppointmentBooking(models.Model):
    """One work order for each booking, once it is booked. It moves and is cancelled with it.

    All of it as superuser: Field Service then mails nobody, as the booking tells the
    customer and the colleague.
    """

    _inherit = "pan.appointment.booking"

    work_order_id = fields.Many2one(
        "fsm.order",
        "Work Order",
        ondelete="set null",
        copy=False,
        readonly=True,
        groups=FIELD_SERVICE,
    )
    # Stays when somebody deletes the order: no second one by itself then.
    had_work_order = fields.Boolean(
        copy=False, readonly=True, groups="base.group_system"
    )
    create_work_order = fields.Boolean(related="type_id.create_work_order")

    _work_order_unique = models.Constraint(
        "UNIQUE(work_order_id)", "This work order belongs to another appointment."
    )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_work_order(vals_list)
        bookings = super().create(vals_list)
        if not self._is_importing():
            for booking in bookings._as_app():
                booking._make_work_order()
        return bookings

    def write(self, vals):
        self._check_work_order([vals])
        return super().write(vals)

    def _check_work_order(self, vals_list):
        """The order is written as superuser: nobody points a booking to one of somebody else."""
        if not self.env.su and any(OURS & vals.keys() for vals in vals_list):
            raise AccessError(self.env._("The appointment makes its own work order."))

    def _without_inner_defaults(self):
        self = super()._without_inner_defaults()
        if self.env.su:
            return self
        inner = {f"default_{name}" for name in OURS}
        return self.with_context(
            {k: v for k, v in self.env.context.items() if k not in inner}
        )

    def _tell_change(self, before):
        if self.env.context.get("pan_from_order") is not RAW:
            self._as_app()._sync_work_order(before)
        return super()._tell_change(before)

    def _notify(self, colleagues, news):
        """Who gets the order in Field Service is told there."""
        by_order = self.env.context.get("pan_from_order") is RAW
        if by_order and news in OPEN:
            return None
        return super()._notify(colleagues, news)

    def _counts_itself(self, person, start, stop):
        """Whether the booking keeps this person away already, by its places: a class has many at one time."""
        return bool(
            self.filtered(
                lambda b: b.user_id == person and (b.start, b.stop) == (start, stop)
            ).filtered_domain(self._get_holding_domain())
        )

    # The order

    def _make_work_order(self):
        """By itself. A booking never fails because of it: the office hears why there is none."""
        self.ensure_one()
        if (
            self.state not in MADE
            or not self.create_work_order
            or self.work_order_id
            or self.had_work_order
        ):
            return
        try:
            with self.env.cr.savepoint():
                self._create_work_order()
        except UserError as error:
            self._ask_office(self, "none", str(error))

    def _create_work_order(self):
        office = self._get_office_user() or self.env.user
        # Who is responsible has made it: that is who a technician answers with Can't do.
        Order = self._for_work_order(self.env["fsm.order"].with_user(office).sudo())
        order = Order.create(self._get_work_order_values())
        self.with_context(pan_raw=RAW).write(
            {"work_order_id": order.id, "had_work_order": True}
        )

    def _for_work_order(self, records):
        """In the company of the booking, and without what somebody sent as a default."""
        context = {
            **clean_context(self.env.context),
            "allowed_company_ids": self.company_id.ids,
            "lang": self._get_work_order_lang(),
            "mail_create_nosubscribe": True,
        }
        return records.with_context(context)

    def _get_work_order_lang(self):
        """That of who does the work, or of the company."""
        reader = self._get_worker().partner_id or self.company_id.partner_id
        return languages.reads(self.env, reader, self.company_id)

    def _get_worker(self):
        if not self.user_id:
            return self.env["fsm.person"]
        return self._if_usable(
            self.env["fsm.person"].search(
                [("partner_id", "=", self.user_id.partner_id.id)], limit=1
            )
        )

    def _if_usable(self, record):
        """Only what an order of this company may have."""
        if "active" in record._fields:
            record = record.filtered("active")
        return record.filtered_domain(record._check_company_domain(self.company_id))

    def _get_work_order_values(self):
        kind, worker = self.type_id, self._get_worker()
        template = self._if_usable(kind.work_order_template_id)
        team = (
            self._if_usable(kind.work_order_team_id)
            or self._if_usable(template.team_id)
            or self._if_usable(worker.team_id)
        )
        lang = self._get_work_order_lang()
        values = {
            "company_id": self.company_id.id,
            "location_id": self._get_work_order_location().id,
            "pan_title": kind.with_context(lang=lang).name,
            "description": self._get_work_order_notes(lang),
            "scheduled_date_start": self.start,
            "scheduled_date_end": self.stop,
            "person_id": worker.id,
            "type": (kind.work_order_type_id or template.type_id).id,
            "template_id": template.id,
            "category_ids": [fields.Command.set(template.category_ids.ids)],
        }
        if team:
            values["team_id"] = team.id
        return values

    def _get_work_order_location(self):
        """As for a helpdesk ticket: the place of the customer, made when there is none."""
        if not self._if_usable(self.partner_id):
            raise UserError(
                self.env._("%s belongs to another company.", self.partner_id.name)
            )
        Order = self._for_work_order(self.env["fsm.order"])
        return Order._pan_ticket_location(self)

    def _get_work_order_notes(self, lang):
        """What the customer answered, and what they typed that is not on their contact."""
        booking = self.with_context(lang=lang)
        partner = booking.partner_id
        lines = [
            (name, booking[name])
            for name, known in (
                ("contact_name", partner.name),
                ("email", partner.email),
                ("phone", partner.phone),
            )
            if booking[name] and booking[name] != known
        ]
        if booking.places > 1:
            lines.append(("places", booking.places))
        for name in ("guest_ids", "resource_ids"):
            if booking[name]:
                names = [r.display_name for r in booking[name]]
                lines.append((name, ", ".join(names)))
        lines = [
            (booking._fields[name]._description_string(booking.env), value)
            for name, value in lines
        ]
        for question, inputs in booking.answer_ids.grouped("question_id").items():
            if answer := ", ".join(a.value for a in inputs if a.value):
                lines.append((question.name, answer))
        if not lines:
            return False
        return self.env["ir.qweb"]._render(
            "pan_field_service_appointment.work_order_notes",
            {"lines": lines},
            lang=lang,
            minimal_qcontext=True,
        )

    # What happens to the booking afterwards

    def _sync_work_order(self, before):
        """The order is where the booking is, as long as nobody began on it."""
        self.ensure_one()
        order = self._for_work_order(self.work_order_id)
        if not order:
            if before["state"] not in MADE:
                self._make_work_order()
            return
        off = order.is_closed and not order._pan_is_done()
        again = before["state"] == "cancelled" and self.state in OPEN
        if self.state == "cancelled":
            if off or before["state"] == "cancelled":
                return
            values = {"stage_id": self.env.ref("fieldservice.fsm_stage_cancelled").id}
        elif self.state in OPEN:
            values = self._get_changed_values(order, before, again)
            if again and off:
                values["stage_id"] = order._default_stage_id().id
        else:
            return
        if not values:
            return
        if order._pan_was_begun() or (order.is_closed and not (again and off)):
            self._ask_office(order, self.state)
            return
        try:
            with self.env.cr.savepoint():
                order.write(values)
        except UserError as error:
            self._ask_office(order, self.state, str(error))

    def _get_changed_values(self, order, before, again):
        values = {}
        if again or before["moment"] != (self.start, self.stop):
            values["scheduled_date_start"] = self.start
            values["scheduled_date_end"] = self.stop
        person = before["person"]
        if again or person != self.user_id:
            # Somebody the office chose instead stays on it.
            if not order.person_id or order.person_id.partner_id == person.partner_id:
                values["person_id"] = self._get_worker().id
        customer = self.partner_id.commercial_partner_id
        if order.pan_customer_id.commercial_partner_id != customer and (
            before["customer"] != self._get_customer_key(self.partner_id, self.email)
        ):
            values["location_id"] = self._get_work_order_location().id
        return values

    # The office

    def _get_office_user(self):
        """Who plans, the responsible of the type first."""
        planners = self.env.ref(OFFICE).sudo().all_user_ids.sorted("id")
        planners = planners.filtered(
            lambda u: u.active and not u.share and self.company_id in u.company_ids
        )
        return (self.type_id.user_id & planners) or planners[:1]

    def _ask_office(self, record, news, why=False):
        """An activity for what somebody has to do by hand."""
        user = self._get_office_user() or self.type_id.user_id
        user = user or self.env.user
        lang = languages.reads(self.env, user.partner_id, self.company_id)
        booking = self.with_context(lang=lang)
        _ = booking.env._
        if news == "none":
            summary = _("No work order for this appointment")
        elif news == "cancelled":
            summary = _("Appointment cancelled")
        else:
            summary = _("Appointment changed")
        lines = [booking.display_name, booking._format_when(user.tz or self.tz, lang)]
        if record != self and not why:
            why = _("%s was started, signed or closed already.", record.name)
        record.with_context(lang=lang).activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            summary=summary,
            note=self.env["ir.qweb"]._render(
                "pan_field_service_appointment.office_note",
                {"lines": [*lines, why]},
                lang=lang,
                minimal_qcontext=True,
            ),
        )

    # Buttons

    def action_create_work_order(self):
        """By hand: of an appointment from before the switch, or when it could not be made."""
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group(OFFICE):
            raise AccessError(self.env._("Ask the office to make the work order."))
        booking = self._as_app()
        if not booking.work_order_id:
            if booking.state not in MADE:
                raise UserError(self.env._("Confirm the appointment first."))
            booking._create_work_order()
        return self.action_work_order()

    def action_work_order(self):
        self.ensure_one()
        order = self.work_order_id
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Work Order"),
            "res_model": "fsm.order",
            "res_id": order.id,
            "views": [(order.get_formview_id(), "form")],
        }
