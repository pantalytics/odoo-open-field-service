# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, fields, models
from odoo.tools import float_compare


class FSMOrder(models.Model):
    """Materials used on site.

    With Inventory installed (never a dependency) Done takes them out of stock:
    of the worker's default warehouse when they have one (their van), else of
    the company's.
    """

    _inherit = "fsm.order"

    pan_material_ids = fields.One2many(
        "pan.fsm.material", "order_id", string="Materials"
    )

    def write(self, vals):
        res = super().write(vals)
        if vals.get("stage_id"):
            self._pan_deliver_when_done()
        return res

    def _pan_deliver_when_done(self):
        if self.env.get("stock.picking") is None:
            return
        for order in self.sudo():
            if order.is_closed and order.stage_id.is_invoiceable:
                order._pan_deliver_materials()

    def _pan_warehouse(self, company):
        users = self._pan_workers().user_ids
        if "property_warehouse_id" in users._fields:  # Sales and Inventory
            own = users.with_company(company).property_warehouse_id[:1]
            if own:
                return own
        return self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)], limit=1
        )

    def _pan_deliver_materials(self):
        """What is on the order and not taken from stock yet."""
        self.ensure_one()
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        used = self.pan_material_ids.filtered(
            lambda m: (
                m.product_id.type == "consu"
                and float_compare(m.quantity, m.delivered, precision_digits=digits) > 0
            )
        )
        company = self.company_id
        warehouse = self._pan_warehouse(company) if used else None
        if not warehouse:
            return
        customer = self.location_id.partner_id
        source = warehouse.lot_stock_id
        there = customer.with_company(company).property_stock_customer
        picking = (
            self.env["stock.picking"]
            .with_company(company)
            .create(
                {
                    "picking_type_id": warehouse.out_type_id.id,
                    "partner_id": customer.id,
                    "origin": self.name,
                    "location_id": source.id,
                    "location_dest_id": there.id,
                    "move_ids": [
                        Command.create(
                            {
                                "product_id": material.product_id.id,
                                "product_uom_qty": material.quantity
                                - material.delivered,
                                "product_uom": material.product_id.uom_id.id,
                                "location_id": source.id,
                                "location_dest_id": there.id,
                            }
                        )
                        for material in used
                    ],
                }
            )
        )
        for material in used:
            material.delivered = material.quantity
        picking.action_confirm()
        if any(m.product_id.tracking != "none" for m in used):
            # Which serial number it was, the office fills in.
            self.message_post(
                body=self.env._(
                    "Delivery %s waits for the lot or serial numbers.", picking.name
                ),
                subtype_xmlid="mail.mt_note",
            )
            return
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_sms=True, skip_backorder=True).button_validate()
