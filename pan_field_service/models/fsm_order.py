# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta
from urllib.parse import quote_plus

import pytz

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

MAPS_URL = "https://www.google.com/maps/search/?api=1&query="
STAGE_SCHEDULED = "pan_field_service.fsm_stage_scheduled"
STAGE_IN_PROGRESS = "pan_field_service.fsm_stage_in_progress"


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    pan_customer_id = fields.Many2one(
        "res.partner",
        string="Customer",
        related="location_id.owner_id",
    )
    pan_customer_phone = fields.Char(
        string="Customer phone", compute="_compute_pan_customer_phone"
    )
    pan_address = fields.Char(string="Address", compute="_compute_pan_address")
    pan_maps_url = fields.Char(string="Route", compute="_compute_pan_address")
    pan_photo_ids = fields.One2many("pan.fsm.photo", "order_id", string="Photos")
    pan_photo_count = fields.Integer(compute="_compute_pan_photo_count")

    @api.depends("location_id.contact_id.phone", "location_id.owner_id.phone")
    def _compute_pan_customer_phone(self):
        for order in self:
            location = order.location_id
            order.pan_customer_phone = (
                location.contact_id.phone or location.owner_id.phone or location.phone
            )

    @api.depends(
        "location_id.street",
        "location_id.street2",
        "location_id.zip",
        "location_id.city",
        "location_id.state_id",
        "location_id.country_id",
    )
    def _compute_pan_address(self):
        for order in self:
            loc = order.location_id
            city = " ".join(p for p in (loc.zip, loc.city) if p)
            parts = [loc.street, loc.street2, city, loc.state_id.name]
            parts.append(loc.country_id.name)
            address = ", ".join(p for p in parts if p)
            order.pan_address = address
            order.pan_maps_url = MAPS_URL + quote_plus(address) if address else False

    @api.depends("pan_photo_ids")
    def _compute_pan_photo_count(self):
        for order in self:
            order.pan_photo_count = len(order.pan_photo_ids)

    # A New order that has a person and a start time is Scheduled.

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._pan_mark_scheduled()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if {"person_id", "scheduled_date_start"} & set(vals):
            self._pan_mark_scheduled()
        return res

    def _pan_mark_scheduled(self):
        new = self.env.ref("fieldservice.fsm_stage_new")
        ready = self.filtered(
            lambda o: o.stage_id == new and o.person_id and o.scheduled_date_start
        )
        if ready:
            ready.write({"stage_id": self.env.ref(STAGE_SCHEDULED).id})

    # My work today

    @api.model
    def _pan_today_bounds(self):
        """Today in the user's time zone, as naive UTC datetimes."""
        tz = pytz.timezone(self.env.user.tz or "UTC")
        now = pytz.utc.localize(fields.Datetime.now()).astimezone(tz)
        day = now.date()
        start = tz.localize(datetime.combine(day, time.min))
        end = tz.localize(datetime.combine(day + timedelta(days=1), time.min))
        return (
            start.astimezone(pytz.utc).replace(tzinfo=None),
            end.astimezone(pytz.utc).replace(tzinfo=None),
        )

    @api.model
    def _pan_my_work_today_domain(self):
        start, end = map(fields.Datetime.to_string, self._pan_today_bounds())
        uid = self.env.uid
        mine = Domain("person_id.partner_id.user_ids", "in", uid) | Domain(
            "person_ids.partner_id.user_ids", "in", uid
        )
        today = (
            Domain("scheduled_date_start", ">=", start)
            & Domain("scheduled_date_start", "<", end)
        ) | Domain("pan_timer_running", "=", True)
        return list(mine & today)

    @api.model
    def pan_action_my_work_today(self):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_field_service.action_my_work_today_window"
        )
        action["domain"] = self._pan_my_work_today_domain()
        return action

    # Invoice: fieldservice_account links invoice lines to the order

    def pan_action_create_invoice(self):
        self.ensure_one()
        if not self.stage_id.is_invoiceable:
            raise UserError(self.env._("Finish the work order before you invoice it."))
        if self.invoice_ids:
            raise UserError(self.env._("This work order already has an invoice."))
        if not self.pan_duration:
            raise UserError(
                self.env._(
                    "No time was recorded on this work order, so there is nothing to invoice."
                )
            )
        product = self.env.ref("pan_field_service.product_field_service_hour")
        company = self.company_id or self.env.company
        move = (
            self.env["account.move"]
            .with_company(company)
            .create(
                {
                    "move_type": "out_invoice",
                    "company_id": company.id,
                    "partner_id": self.location_id.owner_id.id,
                    "invoice_origin": self.name,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "product_id": product.id,
                                "name": self.env._(
                                    "%(product)s, work order %(order)s",
                                    product=product.name,
                                    order=self.name,
                                ),
                                "quantity": round(self.pan_duration, 2),
                            }
                        )
                    ],
                }
            )
        )
        self.invoice_lines = [Command.link(line.id) for line in move.invoice_line_ids]
        return self.action_view_invoices()
