# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models

# Others read a ticket with all its fields, without its orders.
FIELD_SERVICE = "fieldservice.group_fsm_user_own"


class HelpdeskTicket(models.Model):
    _inherit = "helpdesk.ticket"

    pan_work_order_ids = fields.One2many(
        "fsm.order",
        "pan_source_id",
        domain=[("pan_source_model", "=", "helpdesk.ticket")],
        string="Work orders",
        readonly=True,
        groups=FIELD_SERVICE,
    )
    pan_work_order_count = fields.Integer(
        compute="_compute_pan_work_order_count", groups=FIELD_SERVICE
    )

    @api.depends("pan_work_order_ids")
    def _compute_pan_work_order_count(self):
        for ticket in self:
            ticket.pan_work_order_count = len(ticket.pan_work_order_ids)

    def write(self, vals):
        """Helpdesk Pro writes which ticket a merged one goes on in. The work goes
        with it, or somebody there sends a second technician."""
        res = super().write(vals)
        if vals.get("pan_merged_into_id"):
            orders = self.env["fsm.order"].sudo().with_context(active_test=False)
            orders = orders.search(
                [
                    ("pan_source_model", "=", self._name),
                    ("pan_source_id", "in", self.ids),
                ]
            )
            goes_on = {"pan_source_id": vals["pan_merged_into_id"]}
            if "ticket_id" in orders._fields:  # OCA helpdesk_mgmt_fieldservice
                goes_on["ticket_id"] = vals["pan_merged_into_id"]
            orders.write(goes_on)
        return res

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
