# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class HelpdeskTicket(models.Model):
    _inherit = "helpdesk.ticket"

    pan_work_order_ids = fields.One2many(
        "fsm.order",
        "pan_source_id",
        domain=[("pan_source_model", "=", "helpdesk.ticket")],
        string="Work orders",
        readonly=True,
    )
    pan_work_order_count = fields.Integer(compute="_compute_pan_work_order_count")

    @api.depends("pan_work_order_ids")
    def _compute_pan_work_order_count(self):
        for ticket in self:
            ticket.pan_work_order_count = len(ticket.pan_work_order_ids)

    def pan_action_create_work_order(self):
        return self.env["fsm.order"].pan_create_from_tickets(self)

    def pan_action_view_work_orders(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "fieldservice.action_fsm_operation_order"
        )
        orders = self.pan_work_order_ids
        if len(orders) == 1:
            action.update(views=[(False, "form")], res_id=orders.id)
        else:
            action["domain"] = [("id", "in", orders.ids)]
        return action
