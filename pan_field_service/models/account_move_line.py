# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, fields, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    pan_fsm_material_id = fields.Many2one(
        "pan.fsm.material",
        string="Work order material",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
    )

    def _copy_data_extend_business_fields(self, values):
        """A credit note, and the invoice that replaces a credited one, belong
        to the same work orders."""
        super()._copy_data_extend_business_fields(values)
        orders = self.sudo().fsm_order_ids
        if orders:
            values["fsm_order_ids"] = [Command.set(orders.ids)]
        if self.pan_fsm_material_id:
            values["pan_fsm_material_id"] = self.pan_fsm_material_id.id

    def _pan_is_hours(self):
        """Whether this line of a work order bills its hours one by one. A line
        in another unit, or one from a sales order (OCA fieldservice_sale), is
        a price for the work as a whole."""
        self.ensure_one()
        if "sale_line_ids" in self._fields and self.sale_line_ids:
            return False
        hour = self.env.ref("uom.product_uom_hour")
        return not self.product_uom_id or self.product_uom_id._has_common_reference(
            hour
        )

    def _pan_hours(self):
        self.ensure_one()
        if not self.product_uom_id:
            return self.quantity
        hour = self.env.ref("uom.product_uom_hour")
        return self.product_uom_id._compute_quantity(self.quantity, hour, round=False)

    def _pan_unit_price(self):
        """Per hour, after the discount."""
        hours = self._pan_hours()
        return (
            self.price_unit * self.quantity * (1 - self.discount / 100) / hours
            if hours
            else 0
        )
