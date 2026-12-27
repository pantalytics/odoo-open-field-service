# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import fields, models
from odoo.addons.pan_appointments.tools import merge
from odoo.fields import Domain

IN_MY_COMPANY = "[('company_id', 'in', [False, company_id])]"
# As in the calendar file of an order that does not say how long it takes.
NO_END = timedelta(hours=1)


class AppointmentType(models.Model):
    _inherit = "pan.appointment.type"

    create_work_order = fields.Boolean("Create Work Orders")
    work_order_type_id = fields.Many2one(
        "fsm.order.type", "Order Type", ondelete="set null"
    )
    work_order_team_id = fields.Many2one(
        "fsm.team", "Field Service Team", ondelete="set null", domain=IN_MY_COMPANY
    )
    work_order_template_id = fields.Many2one(
        "fsm.template", "Order Template", ondelete="set null", domain=IN_MY_COMPANY
    )

    def _get_people_agenda(self, people, start, stop, booking=None):
        """Who is on a work order is not free. Nothing else says so: an order is no meeting."""
        agenda = super()._get_people_agenda(people, start, stop, booking)
        busy = self._get_work_order_times(people, start, stop, booking)
        return {
            person_id: (merge([*away, *busy[person_id]]), bookings)
            for person_id, (away, bookings) in agenda.items()
        }

    def _get_work_order_times(self, people, start, stop, booking=None):
        by_partner = {p.partner_id: p for p in people.sudo()}
        partners = [partner.id for partner in by_partner]
        orders = (
            self.env["fsm.order"]
            .sudo()
            .search(
                (
                    Domain("person_id.partner_id", "in", partners)
                    | Domain("person_ids.partner_id", "in", partners)
                )
                & Domain("is_closed", "=", False)
                & Domain("scheduled_date_start", "<", stop)
                & (
                    Domain("scheduled_date_end", ">", start)
                    | Domain("scheduled_date_start", ">", start - NO_END)
                )
            )
        )
        busy = defaultdict(list)
        for order in orders:
            own = order.pan_booking_ids
            if booking and own.id in booking.ids:
                continue  # it moves along
            first, last = order.scheduled_date_start, order.scheduled_date_end
            if not last or last <= first:
                last = first + NO_END
            for partner in (order.person_id | order.person_ids).partner_id:
                person = by_partner.get(partner)
                if not person or own._counts_itself(person, first, last):
                    continue
                busy[person.id].append((first, last))
        return busy
