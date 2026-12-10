# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError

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
        if getattr(self.env.cr, "readonly", False):
            return
        installed = self.env["ir.module.module"].search_count(
            [("name", "=", "pan_field_service"), ("state", "=", "installed")]
        )
        if installed:
            self._pan_sync_helpdesk_action()

    @api.model
    def _pan_sync_helpdesk_action(self):
        if self.env.get("helpdesk.ticket") is None:
            return False
        action = self.env.ref(HELPDESK_ACTION, raise_if_not_found=False)
        if action:
            return action
        ticket_model = self.env["ir.model"]._get("helpdesk.ticket")
        action = (
            self.env["ir.actions.server"]
            .sudo()
            .create(
                {
                    "name": "Create work order",
                    "model_id": ticket_model.id,
                    "binding_model_id": ticket_model.id,
                    "binding_view_types": "form,list",
                    "state": "code",
                    "code": "action = env['fsm.order'].pan_create_from_tickets(records)",
                    "group_ids": [
                        (4, self.env.ref("fieldservice.group_fsm_dispatcher").id)
                    ],
                }
            )
        )
        self.env["ir.model.data"].sudo()._update_xmlids(
            [{"xml_id": HELPDESK_ACTION, "record": action, "noupdate": True}]
        )
        return action

    @api.model
    def pan_create_from_tickets(self, tickets):
        orders = self.browse()
        for ticket in tickets:
            customer = ticket.partner_id.commercial_partner_id
            if not customer:
                raise UserError(
                    self.env._(
                        "Set the customer on ticket %s first.", ticket.display_name
                    )
                )
            location = self.env["fsm.location"].search(
                ["|", ("owner_id", "=", customer.id), ("partner_id", "=", customer.id)],
                order="id",
                limit=1,
            )
            if not location:
                raise UserError(
                    self.env._(
                        "%s has no service location yet. Add one in Field Service, Master Data, Locations.",
                        customer.display_name,
                    )
                )
            vals = {
                "location_id": location.id,
                "description": Markup("<p><b>%s</b></p>%s")
                % (ticket.name, ticket.description or ""),
                "pan_source_model": ticket._name,
                "pan_source_id": ticket.id,
            }
            if "ticket_id" in self._fields:  # OCA helpdesk_mgmt_fieldservice
                vals["ticket_id"] = ticket.id
            order = self.create(vals)
            ticket.message_post(
                body=self.env._("Work order %s created.", order.name),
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
