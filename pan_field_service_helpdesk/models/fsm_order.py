# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    pan_ticket_id = fields.Many2one(
        "helpdesk.ticket", string="From ticket", compute="_compute_pan_ticket_id"
    )

    @api.depends("pan_source_model", "pan_source_id")
    def _compute_pan_ticket_id(self):
        Ticket = self.env["helpdesk.ticket"]
        for order in self:
            from_ticket = order.pan_source_model == Ticket._name
            ticket = Ticket.browse(order.pan_source_id if from_ticket else [])
            order.pan_ticket_id = ticket.exists()
