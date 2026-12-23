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
        """What is on the order and not taken from stock yet goes out, and what
        was taken and turned out not to be used comes back."""
        self.ensure_one()
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        out, back = {}, {}
        for material in self.pan_material_ids:
            left = material.quantity - material.delivered
            sign = float_compare(left, 0, precision_digits=digits)
            if material.product_id.type == "consu" and sign:
                (out if sign > 0 else back)[material] = abs(left)
        for materials, returned in ((out, False), (back, True)):
            if materials:
                self._pan_move_materials(materials, returned)

    def _pan_move_materials(self, materials, returned):
        company = self.company_id
        warehouse = self._pan_warehouse(company)
        if not warehouse:
            return
        customer = self.location_id.partner_id
        stock = warehouse.lot_stock_id
        there = customer.with_company(company).property_stock_customer
        source, target = (there, stock) if returned else (stock, there)
        kind = warehouse.in_type_id if returned else warehouse.out_type_id
        moves = [
            Command.create(
                {
                    "product_id": material.product_id.id,
                    "product_uom_qty": count,
                    "product_uom": material.product_id.uom_id.id,
                    "location_id": source.id,
                    "location_dest_id": target.id,
                }
            )
            for material, count in materials.items()
        ]
        picking = (
            self.env["stock.picking"]
            .with_company(company)
            .create(
                {
                    "picking_type_id": kind.id,
                    "partner_id": customer.id,
                    "origin": self.name,
                    "location_id": source.id,
                    "location_dest_id": target.id,
                    "move_ids": moves,
                }
            )
        )
        for material in materials:
            material.delivered = material.quantity
        picking.action_confirm()
        if any(material.product_id.tracking != "none" for material in materials):
            # Which serial number it was, the office fills in.
            self.message_post(
                body=self.env._(
                    "%s waits for the lot or serial numbers.", picking.name
                ),
                subtype_xmlid="mail.mt_note",
            )
            return
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_sms=True, skip_backorder=True).button_validate()
