# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError

from .importing import is_import


class PanFsmMaterial(models.Model):
    """Which lot or serial number was used, as it was scanned or typed.

    The number is text: Inventory is never a dependency, and a number the stock
    does not know is still what is on the machine now.
    """

    _inherit = "pan.fsm.material"

    lot_name = fields.Char(string="Lot/Serial Number", copy=False)
    lot_type = fields.Char(compute="_compute_lot_type", compute_sudo=True)

    @api.depends("product_id")
    def _compute_lot_type(self):
        """lot, serial or empty."""
        tracked = "tracking" in self.env["product.product"]._fields
        for material in self:
            kind = tracked and material.product_id.tracking
            material.lot_type = kind if kind in ("lot", "serial") else False

    @api.onchange("product_id")
    def _onchange_product_id_lot(self):
        if self.product_id != self._origin.product_id:
            self.lot_name = False

    @api.onchange("lot_name")
    def _onchange_lot_name(self):
        if self.lot_name and self.lot_type == "serial" and self.quantity > 1:
            self.quantity = 1

    @api.constrains("lot_name", "quantity", "product_id", "order_id")
    def _check_serial_number(self):
        if is_import(self.env):
            return
        for material in self.filtered("lot_name"):
            if material.sudo().lot_type != "serial":
                continue
            unit = material.product_id.uom_id
            if unit.compare(material.quantity, 1) > 0:
                raise ValidationError(
                    self.env._(
                        "%s is one serial number, so one piece. Add a line for the next.",
                        material.lot_name,
                    )
                )
            twins = material.order_id.pan_material_ids.filtered(
                lambda m, one=material: (
                    m.product_id == one.product_id and m.lot_name == one.lot_name
                )
            )
            if len(twins) > 1:
                raise ValidationError(
                    self.env._(
                        "Serial number %s is on this work order already.",
                        material.lot_name,
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._pan_clean_lot(vals) for vals in vals_list])

    def write(self, vals):
        vals = self._pan_clean_lot(vals)
        if "product_id" in vals and "lot_name" not in vals:
            others = self.filtered(lambda m: m.product_id.id != vals["product_id"])
            if others.filtered("lot_name"):
                # The number was of the other product.
                super(PanFsmMaterial, others).write({**vals, "lot_name": False})
                return super(PanFsmMaterial, self - others).write(vals)
        return super().write(vals)

    @api.model
    def _pan_clean_lot(self, vals):
        """A scanner sends a space or a line end along."""
        if "lot_name" not in vals:
            return vals
        return {**vals, "lot_name": (vals["lot_name"] or "").strip() or False}

    @api.model
    def pan_lots(self, order_id, product_id):
        """The numbers of this product in the stock of who does this order, to
        choose from. A technician may not read those in Inventory."""
        order = self.env["fsm.order"].browse(order_id)
        order.check_access("read")
        if self.env.get("stock.quant") is None:
            return []
        order = order.sudo()
        warehouse = order._pan_warehouse(order.company_id)
        quants = self.env["stock.quant"].sudo()
        quants = quants.search(
            [
                ("product_id", "=", product_id),
                ("location_id", "child_of", warehouse.lot_stock_id.ids),
                ("lot_id", "!=", False),
                ("quantity", ">", 0),
            ],
            limit=200,
        )
        used = order.pan_material_ids.filtered(lambda m: m.lot_type == "serial")
        return sorted(set(quants.lot_id.mapped("name")) - set(used.mapped("lot_name")))


class FSMOrder(models.Model):
    """Lots and serial numbers: what was chosen leaves the stock by itself. What
    has no number, or one the stock does not have, waits for the office."""

    _inherit = "fsm.order"

    pan_has_lots = fields.Boolean("Has Lots", compute="_compute_pan_has_lots")

    @api.depends("pan_material_ids.product_id")
    def _compute_pan_has_lots(self):
        for order in self:
            order.pan_has_lots = any(m.lot_type for m in order.pan_material_ids)

    def _pan_move_lots(self, product, count, moves, only_less):
        """Bring one product with numbers to ``count``, of which some are named
        on the order. A number the office filled in on the delivery counts for a
        material without one."""
        unit = product.uom_id
        named = defaultdict(float)
        for material in self.pan_material_ids:
            if material.product_id == product and material.lot_name:
                named[material.lot_name] += material.quantity
        if unit.compare(count, 0) <= 0:
            named.clear()
        nameless = max(count - sum(named.values()), 0)
        mine = moves.filtered(lambda m: m.product_id == product)
        out = self._pan_lots_out(mine)
        extra = {
            lot: left
            for lot, there in out.items()
            if unit.compare(left := there - named.get(lot.name, 0), 0) > 0
        }
        missing = {
            name: left
            for name, asked in named.items()
            if unit.compare(
                left := asked - sum(n for lot, n in out.items() if lot.name == name), 0
            )
            > 0
        }
        surplus = sum(extra.values()) - nameless
        still_nameless = max(-surplus, 0)
        found = {} if only_less else self._pan_find_lots(product, missing)
        ready = sum(take for taken in found.values() for _lot, take, _from in taken)
        to_wait = sum(missing.values()) + still_nameless - ready
        waiting = mine.filtered(lambda m: m.state != "done")
        leaving = waiting.filtered(lambda m: self._pan_count_out(m) > 0)
        coming = (waiting - leaving).filtered(lambda m: self._pan_count_out(m) < 0)
        more = to_wait - sum(map(self._pan_count_out, leaving))
        if unit.compare(more, 0) < 0:
            self._pan_lower(leaving.sorted("id", reverse=True), -more)
        back = max(surplus, 0) + sum(map(self._pan_count_out, coming))
        if unit.compare(back, 0) < 0:
            self._pan_lower(coming.sorted("id", reverse=True), -back)
        elif unit.compare(back, 0) > 0:
            sure = len(extra) == 1 or not unit.compare(back, sum(extra.values()))
            self._pan_take_back({product: back}, moves, extra, sure)
        for warehouse, taken in found.items():
            total = sum(take for _lot, take, _from in taken)
            self._pan_deliver({product: total}, warehouse, {product: taken})
        if unit.compare(more, 0) > 0 and not only_less:
            self._pan_deliver({product: more})

    def _pan_lots_out(self, moves):
        """How many of each lot are out of the company's stock now."""
        out = defaultdict(float)
        for move in moves.filtered(lambda m: m.state == "done"):
            inside = move.location_id.usage == "internal"
            if inside == (move.location_dest_id.usage == "internal"):
                continue
            for line in move.move_line_ids:
                count = line.product_uom_id._compute_quantity(
                    line.quantity, move.product_id.uom_id
                )
                out[line.lot_id] += count if inside else -count
        return out

    def _pan_find_lots(self, product, names):
        """Where these numbers are, per warehouse: the van first, and else where
        the stock has them. One that is not there in full is left out."""
        found = defaultdict(list)
        if not names:
            return found
        company = self.company_id
        van = self._pan_warehouse(company)
        quants = self.env["stock.quant"].search(
            [
                ("product_id", "=", product.id),
                ("lot_id.name", "in", list(names)),
                ("location_id.usage", "=", "internal"),
                ("location_id.warehouse_id", "!=", False),
                ("company_id", "=", company.id),
                ("quantity", ">", 0),
            ],
            order="id",
        )
        for name, count in names.items():
            there = quants.filtered(lambda q, n=name: q.lot_id.name == n)
            taken, left = [], count
            for quant in there.sorted(lambda q: q.location_id.warehouse_id != van):
                take = min(left, quant.quantity)
                if product.uom_id.compare(take, 0) > 0:
                    taken.append((quant, take))
                    left -= take
            if product.uom_id.compare(left, 0) > 0:
                continue
            for quant, take in taken:
                found[quant.location_id.warehouse_id].append(
                    (quant.lot_id, take, quant.location_id)
                )
        return found

    def _pan_take_lots(self, move, taken):
        """These and no others, also when Inventory reserved another one."""
        move.move_line_ids.unlink()
        move.move_line_ids = [
            Command.create(
                {
                    "product_id": move.product_id.id,
                    "product_uom_id": move.product_id.uom_id.id,
                    "lot_id": lot.id,
                    "quantity": count,
                    "location_id": place.id,
                    "location_dest_id": move.location_dest_id.id,
                    "picking_id": move.picking_id.id,
                }
            )
            for lot, count, place in taken
        ]
