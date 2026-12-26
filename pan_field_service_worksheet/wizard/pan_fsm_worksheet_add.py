# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class PanFsmWorksheetAdd(models.TransientModel):
    _name = "pan.fsm.worksheet.add"
    _description = "Add a worksheet to a work order"

    order_id = fields.Many2one("fsm.order", required=True, ondelete="cascade")
    template_id = fields.Many2one(
        "pan.fsm.worksheet.template",
        string="Worksheet",
        domain="[('id', 'in', template_ids)]",
        ondelete="cascade",
    )
    template_ids = fields.Many2many(
        "pan.fsm.worksheet.template", compute="_compute_template_ids"
    )

    @api.depends("order_id")
    def _compute_template_ids(self):
        Template = self.env["pan.fsm.worksheet.template"]
        for asked in self:
            asked.template_ids = Template.search(asked.order_id._pan_worksheet_domain())

    @api.model_create_multi
    def create(self, vals_list):
        asked = super().create(vals_list)
        asked.order_id.check_access("write")
        return asked

    def action_add(self):
        self.ensure_one()
        order = self.order_id
        order.check_access("write")
        key = f"{self._name},{self.id}"
        # Pressed again when the answer got lost.
        if key not in order.pan_worksheet_ids.mapped("pan_key"):
            order._pan_check_open()
            self.env["pan.fsm.worksheet"].create(
                {
                    "order_id": order.id,
                    "template_id": self.template_id.id,
                    "pan_key": key,
                }
            )
        return {"type": "ir.actions.act_window_close"}
