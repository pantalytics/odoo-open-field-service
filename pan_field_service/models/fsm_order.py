# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta
from urllib.parse import quote_plus

import pytz

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

MAPS_URL = "https://www.google.com/maps/search/?api=1&query="
STAGE_NEW = "fieldservice.fsm_stage_new"
STAGE_SCHEDULED = "pan_field_service.fsm_stage_scheduled"
STAGE_IN_PROGRESS = "pan_field_service.fsm_stage_in_progress"


class FSMOrder(models.Model):
    _inherit = "fsm.order"
    _rec_names_search = ["name", "pan_title"]

    # OCA's is the number alone, which says nothing in a calendar.
    display_name = fields.Char(compute="_compute_display_name", related=None)
    pan_title = fields.Char(string="Subject", help="What the work is, in a few words.")
    pan_customer_phone = fields.Char(
        string="Customer phone", compute="_compute_pan_customer_phone"
    )
    pan_address = fields.Char(string="Address", compute="_compute_pan_address")
    pan_maps_url = fields.Char(string="Route", compute="_compute_pan_address")
    pan_photo_ids = fields.One2many("pan.fsm.photo", "order_id", string="Photos")
    pan_photo_count = fields.Integer(compute="_compute_pan_photo_count")
    pan_my_work = fields.Boolean(
        string="All my work",
        compute="_compute_pan_my_work",
        search="_search_pan_my_work",
    )
    pan_my_work_today = fields.Boolean(
        string="My work today",
        compute="_compute_pan_my_work",
        search="_search_pan_my_work_today",
    )

    @api.depends("name", "pan_title")
    def _compute_display_name(self):
        for order in self:
            parts = (order.name, order.pan_title)
            order.display_name = " ".join(p for p in parts if p)

    pan_is_cancelled = fields.Boolean(
        string="Cancelled", compute="_compute_pan_is_cancelled"
    )

    @api.depends("stage_id")
    def _compute_pan_is_cancelled(self):
        for order in self:
            order.pan_is_cancelled = order.is_closed and not order._pan_is_done()

    @api.depends("location_id.contact_id.phone", "location_id.owner_id.phone")
    def _compute_pan_customer_phone(self):
        for order in self:
            location = order.location_id
            order.pan_customer_phone = (
                location.contact_id.phone or location.owner_id.phone or location.phone
            )

    @api.depends_context("lang")  # the name of the country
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
        scheduled = self._pan_stage(STAGE_SCHEDULED)
        new = self._pan_stage(STAGE_NEW)
        ready = self.filtered(
            lambda o: o.stage_id == new and o.person_id and o.scheduled_date_start
        )
        if scheduled and ready:
            ready.sudo().write({"stage_id": scheduled.id})

    @api.model
    def _pan_stage(self, xmlid):
        """One of the stages of the setup, empty when somebody took it out or
        kept it to another company."""
        stage = self.env.ref(xmlid, raise_if_not_found=False)
        stage = (stage or self.env["fsm.stage"]).sudo().filtered("active")
        if stage.company_id - self.env.companies:
            return self.env["fsm.stage"]
        return stage.with_env(self.env)

    def _default_stage_id(self):
        """OCA takes the first default stage, and Done is one too: with New
        archived an order started there, closed. Here it is an open stage, the
        company's own first when it had those before (see fsm.stage)."""
        company = self.env.company
        shared = Domain("company_id", "in", (company.id, False))
        default = Domain("is_default", "=", True)
        choices = [shared & default, shared]
        if company.sudo().pan_own_stages:
            choices.insert(0, Domain("company_id", "=", company.id) & default)
        for choice in choices:
            stage = self.env["fsm.stage"].search(
                Domain("stage_type", "=", "order")
                & Domain("is_closed", "=", False)
                & choice,
                limit=1,
            )
            if stage:
                return stage
        raise ValidationError(
            self.env._(
                "A work order needs an open stage to start in. Make one, or take New out of the archive."
            )
        )

    @api.model
    def _read_group_stage_ids(self, stages, domain, order=None):
        """The columns of the kanban. For a company with stages of its own the
        shared ones show only when an order is in them."""
        columns = super()._read_group_stage_ids(stages, domain, order=order)
        if all(self.env.companies.sudo().mapped("pan_own_stages")):
            own = columns.filtered("company_id")
            if own:
                return stages.search([("id", "in", (stages | own).ids)], order=order)
        return columns

    def _default_team_id(self):
        """An order needs a team, and a team has one company: a company
        without any gets its own with the first order."""
        Team = self.env["fsm.team"].sudo().with_context(active_test=False)
        company = self.env.company
        if not Team.search_count([("company_id", "=", company.id)], limit=1):
            Team.create({"name": self._pan_free_team_name(), "company_id": company.id})
        return super()._default_team_id()

    @api.model
    def _pan_free_team_name(self):
        """OCA has no two teams of one name, in any company. Every name has an
        English value, so that is the one to look at."""
        Team = self.env["fsm.team"].sudo()
        Team = Team.with_context(active_test=False, lang="en_US")
        first = self.env._("Field Service (%s)", self.env.company.name)
        name, number = first, 1
        while Team.search_count([("name", "=", name)], limit=1):
            number += 1
            name = f"{first} {number}"
        return name

    def get_formview_id(self, access_uid=None):
        """A link in a message opens the technician's own screen."""
        user = self.env["res.users"].browse(access_uid) if access_uid else self.env.user
        if not user.has_group("fieldservice.group_fsm_user_own"):
            return self.env.ref("pan_field_service.fsm_order_form_mobile").id
        return super().get_formview_id(access_uid=access_uid)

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
    def _pan_my_work_domain(self):
        uid = self.env.uid
        return Domain("person_id.partner_id.user_ids", "in", uid) | Domain(
            "person_ids.partner_id.user_ids", "in", uid
        )

    @api.model
    def _pan_my_work_today_domain(self):
        """Planned for today, started before and not finished yet, or without a
        time: those come last, under Not planned."""
        start, end = map(fields.Datetime.to_string, self._pan_today_bounds())
        today = (
            Domain("scheduled_date_start", "<", end)
            & (
                Domain("scheduled_date_start", ">=", start)
                # A job of several days is there on each of them.
                | Domain("scheduled_date_end", ">", start)
            )
        ) | (
            Domain("is_closed", "=", False)
            & (
                Domain("pan_started_at", "!=", False)
                | Domain("scheduled_date_start", "=", False)
            )
        )
        return list(self._pan_my_work_domain() & today)

    @api.depends_context("uid", "tz")
    @api.depends(
        "is_closed",
        "pan_started_at",
        "person_id",
        "person_ids",
        "scheduled_date_end",
        "scheduled_date_start",
    )
    def _compute_pan_my_work(self):
        open_work, today = (
            self._pan_my_work_open_domain(),
            self._pan_my_work_today_domain(),
        )
        for order in self:
            known = order.sudo()
            order.pan_my_work = bool(known.filtered_domain(open_work))
            order.pan_my_work_today = bool(known.filtered_domain(today))

    @api.model
    def _pan_my_work_open_domain(self):
        """Every order of the technician that is still open."""
        return list(self._pan_my_work_domain() & Domain("is_closed", "=", False))

    @api.model
    def _search_pan_my_work(self, operator, value):
        return self._pan_my_work_open_domain() if operator == "in" else NotImplemented

    @api.model
    def _search_pan_my_work_today(self, operator, value):
        return self._pan_my_work_today_domain() if operator == "in" else NotImplemented

    @api.model
    def pan_action_my_work_today(self):
        return self.env["ir.actions.act_window"]._for_xml_id(
            "pan_field_service.action_my_work_today_window"
        )

    @api.model
    def pan_action_my_work(self):
        return self.env["ir.actions.act_window"]._for_xml_id(
            "pan_field_service.action_my_work_window"
        )
