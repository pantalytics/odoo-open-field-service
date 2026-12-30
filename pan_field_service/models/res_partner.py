# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def pan_action_new_work_order(self):
        """An empty work order at this customer, without making a location first."""
        self.ensure_one()
        location = self.env["fsm.location"]._pan_for_partner(self)
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "fieldservice.action_fsm_operation_order"
        )
        action["views"] = [(self.env.ref("fieldservice.fsm_order_form").id, "form")]
        action["context"] = {"default_location_id": location.id}
        return action
