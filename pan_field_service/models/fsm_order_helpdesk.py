# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import SQL

from ..hooks import speak_own_language

HELPDESK_ACTION = "pan_field_service.action_helpdesk_ticket_create_work_order"


class FSMOrder(models.Model):
    """The seam for a helpdesk, without depending on one.

    When ``helpdesk.ticket`` exists (OCA helpdesk_mgmt, which Helpdesk Pro
    builds on), a ticket gets a Create work order action. With OCA's
    ``helpdesk_mgmt_fieldservice`` installed, the order is also linked to
    the ticket through its ``ticket_id``.
    """

    _inherit = "fsm.order"

    pan_source_model = fields.Char(readonly=True, copy=False)
    pan_source_id = fields.Many2oneReference(
        model_field="pan_source_model", readonly=True, copy=False
    )

    def _register_hook(self):
        super()._register_hook()
        # Helpdesk installed after this module: add the ticket action then.
        if self._pan_may_add_actions():
            self._pan_sync_helpdesk_action()

    @api.model
    def _pan_may_add_actions(self):
        if getattr(self.env.cr, "readonly", False):
            return False
        return bool(
            self.env["ir.module.module"].search_count(
                [("name", "=", "pan_field_service"), ("state", "=", "installed")]
            )
        )

    @api.model
    def _pan_sync_helpdesk_action(self):
        dispatcher = self.env.ref("fieldservice.group_fsm_dispatcher")
        return self._pan_sync_action(
            "helpdesk.ticket",
            HELPDESK_ACTION,
            {
                "name": "Create work order",
                "binding_view_types": "form,list",
                "code": "action = env['fsm.order'].pan_create_from_tickets(records)",
                "group_ids": [(4, dispatcher.id)],
            },
        )

    @api.model
    def _pan_sync_action(self, model, xmlid, values):
        """An action of ours in the Actions menu of an app that may not be there."""
        if self.env.get(model) is None:
            return False
        model = self.env["ir.model"]._get(model)
        # Made once per installation of that app: deleted stays deleted.
        params = self.env["ir.config_parameter"].sudo()
        made = params.get_param(xmlid) == str(model.id)
        action = self.env.ref(xmlid, raise_if_not_found=False)
        if not made:
            params.set_param(xmlid, model.id)
        if action or made:
            return action
        action = (
            self.env["ir.actions.server"]
            .sudo()
            .create(
                {
                    "model_id": model.id,
                    "binding_model_id": model.id,
                    "state": "code",
                    **values,
                }
            )
        )
        self.env["ir.model.data"].sudo()._update_xmlids(
            [{"xml_id": xmlid, "record": action, "noupdate": True}]
        )
        speak_own_language(self.env)
        return action

    @api.model
    def _pan_of_ticket(self, ticket):
        """The order somebody else made since, or an earlier press did. The button says
        how many orders its screen showed: with all of them there, another one is meant.
        Who does not say, as an AI or the Actions menu, gets the one still open."""
        orders = self.search(
            [
                ("pan_source_model", "=", ticket._name),
                ("pan_source_id", "=", ticket.id),
            ],
            order="id desc",
        )
        shown = self.env.context.get("pan_work_order_count")
        if shown is None:
            orders = orders.filtered(lambda order: not order.is_closed)
        elif len(orders) <= shown:
            return self.browse()
        return orders[:1]

    @api.model
    def _pan_ticket_location(self, ticket):
        """The one on the ticket (OCA helpdesk_mgmt_fieldservice), or that of the
        address the ticket is for. A person mostly writes for the company."""
        if "fsm_location_id" in ticket._fields and ticket.fsm_location_id:
            return ticket.fsm_location_id
        Location, contact = self.env["fsm.location"], ticket.partner_id
        if contact.type != "delivery" and not Location.search_count(
            [("partner_id", "=", contact.id)], limit=1
        ):
            contact = contact.commercial_partner_id
        return Location._pan_for_partner(contact)

    @api.model
    def pan_create_from_tickets(self, tickets):
        orders = self.browse()
        tickets.check_access("read")
        # Of two people who press together the database makes the second start over.
        self.env.cr.execute(
            SQL(
                "UPDATE %s SET id = id WHERE id = ANY(%s)",
                SQL.identifier(tickets._table),
                tickets.ids,
            )
        )
        for ticket in tickets:
            there = self._pan_of_ticket(ticket)
            if there:
                orders |= there
                continue
            customer = ticket.partner_id.commercial_partner_id
            if not customer:
                raise UserError(
                    self.env._(
                        "Set the customer on ticket %s first.", ticket.display_name
                    )
                )
            vals = {
                "location_id": self._pan_ticket_location(ticket).id,
                "pan_title": ticket.name,
                "description": ticket.description,
                "pan_source_model": ticket._name,
                "pan_source_id": ticket.id,
            }
            if "ticket_id" in self._fields:  # OCA helpdesk_mgmt_fieldservice
                vals["ticket_id"] = ticket.id
            order = self.create(vals)
            ticket.message_post(
                body=self.env._("Work order %s created.", order._get_html_link()),
                message_type="comment",
                subtype_xmlid="mail.mt_note",
            )
            orders |= order
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "fieldservice.action_fsm_operation_order"
        )
        if len(orders) == 1:
            action.update(views=[(False, "form")], res_id=orders.id)
        else:
            action["domain"] = [("id", "in", orders.ids)]
        return action
