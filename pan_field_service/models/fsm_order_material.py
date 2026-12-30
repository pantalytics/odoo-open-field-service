# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import Command, fields, models

CANCELLED = "fieldservice.fsm_stage_cancelled"


class FSMOrder(models.Model):
    """Materials used on site.

    With Inventory installed (never a dependency) Done takes them out of stock:
    of the worker's default warehouse when they have one (their van), else of
    the company's. How many left is read from the deliveries of the order and
    their returns, never counted here: people correct those in Inventory too.
    """

    _inherit = "fsm.order"

    pan_material_ids = fields.One2many(
        "pan.fsm.material", "order_id", string="Materials"
    )
    # The deliveries made here. Ids, for there may be no such model.
    pan_delivery_ids = fields.Json(copy=False, groups=fields.NO_ACCESS)

    def write(self, vals):
        stage = vals.get("stage_id")
        if stage and self.env["fsm.stage"].browse(stage) == self.env.ref(
            CANCELLED, raise_if_not_found=False
        ):
            self.sudo().pan_material_ids._pan_check_not_invoiced()
        res = super().write(vals)
        if stage:
            self._pan_sync_stock()
        return res

    def unlink(self):
        materials = self.sudo().pan_material_ids
        materials._pan_check_not_invoiced()
        materials.unlink()  # back into stock first
        return super().unlink()

    def _pan_is_cancelled(self):
        cancelled = self.env.ref(CANCELLED, raise_if_not_found=False)
        return bool(cancelled) and self.stage_id == cancelled

    def _pan_sync_stock(self, changed=None):
        """Bring Inventory to what is on the order. A Done order took its
        materials, a cancelled one nothing. Of an open one that was Done before
        only what is taken off it (``changed`` products) comes back now."""
        if self.env.get("stock.picking") is None:
            return
        for order in self.sudo():
            used = order._pan_parts(
                [(m.product_id, m.quantity) for m in order.pan_material_ids]
            )
            before = order._pan_parts([(product, 1) for product in changed or ()])
            done = order._pan_is_done()
            if done:
                wanted = dict.fromkeys(before, 0) | used
            elif order._pan_is_cancelled():
                wanted = dict.fromkeys([*used, *before], 0)
            else:
                wanted = {product: used.get(product, 0) for product in before}
            if wanted:
                order._pan_move_to(wanted, only_less=not done)

    def _pan_parts(self, products):
        """What leaves the stock per product: of a kit its parts, which is how
        Manufacturing delivers it."""
        parts = defaultdict(float)
        bom = self.env.get("mrp.bom")
        for product, count in products:
            kit = None
            if bom is not None:
                kit = bom._bom_find(
                    product, company_id=self.company_id.id, bom_type="phantom"
                )[product]
            if kit:
                times = product.uom_id._compute_quantity(count, kit.product_uom_id)
                _kits, lines = kit.explode(product, times / kit.product_qty)
                for line, values in lines:
                    unit = line.product_id.uom_id
                    parts[line.product_id] += line.product_uom_id._compute_quantity(
                        values["qty"], unit
                    )
            else:
                parts[product] += count
        return {p: count for p, count in parts.items() if p.type == "consu"}

    def _pan_stock_moves(self):
        """Of the deliveries made here, what was left of them and what came back."""
        Picking = self.env["stock.picking"]
        found = new = Picking.browse(self.pan_delivery_ids or []).exists()
        while new:
            new = Picking.search(
                ["|", ("backorder_id", "in", new.ids), ("return_id", "in", new.ids)]
            )
            new -= found
            found |= new
        return found.move_ids.filtered(lambda move: move.state != "cancel")

    def _pan_count_out(self, move):
        """How many this move takes out of the company's stock, done or still
        to do. Less than zero for a return."""
        inside = move.location_id.usage == "internal"
        if inside == (move.location_dest_id.usage == "internal"):
            return 0
        count = move.product_qty
        if move.state == "done":
            unit = move.product_id.uom_id
            count = move.product_uom._compute_quantity(move.quantity, unit)
        return count if inside else -count

    def _pan_move_to(self, wanted, only_less):
        """Deliver or take back until ``wanted`` of each product is out."""
        self.ensure_one()
        moves = self._pan_stock_moves()
        out, back = {}, {}
        for product, count in wanted.items():
            if product.tracking != "none":
                self._pan_move_lots(product, count, moves, only_less)
                continue
            unit = product.uom_id
            mine = moves.filtered(lambda m, p=product: m.product_id == p)
            change = count - sum(map(self._pan_count_out, mine))
            more = unit.compare(change, 0)
            if not more or (more > 0 and only_less):
                continue
            # What still waits the other way is lowered first.
            waiting = mine.filtered(
                lambda m, more=more: (
                    m.state != "done" and self._pan_count_out(m) * more < 0
                )
            )
            left = self._pan_lower(waiting.sorted("id", reverse=True), abs(change))
            if unit.compare(left, 0) > 0:
                (out if more > 0 else back)[product] = left
        self._pan_deliver(out)
        self._pan_take_back(back, moves)

    def _pan_lower(self, moves, count):
        """Take ``count`` off moves that are not done. What is left to move."""
        for move in moves:
            unit = move.product_id.uom_id
            if unit.compare(count, 0) <= 0:
                break
            left = move.product_qty - count
            if unit.compare(left, 0) > 0:
                move.product_uom_qty = unit._compute_quantity(left, move.product_uom)
                move._action_assign()
                return 0
            count -= move.product_qty
            move._action_cancel()
        return count

    def _pan_warehouse(self, company):
        users = self._pan_workers().user_ids
        if "property_warehouse_id" in users._fields:  # Sales and Inventory
            own = users.with_company(company).property_warehouse_id[:1]
            if own:
                return own
        return self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)], limit=1
        )

    def _pan_deliver(self, products, warehouse=None, lots=None):
        """``lots`` per product: which ones, how many and from which shelf."""
        company = self.company_id
        if products and not warehouse:
            warehouse = self._pan_warehouse(company)
        if not products or not warehouse:
            return
        customer = self.location_id.partner_id
        source = warehouse.lot_stock_id
        target = customer.with_company(company).property_stock_customer
        moves = [
            {
                "product_id": product.id,
                "product_uom_qty": count,
                "product_uom": product.uom_id.id,
                "location_id": source.id,
                "location_dest_id": target.id,
            }
            for product, count in products.items()
        ]
        chosen = [(lots or {}).get(product) for product in products]
        picking = self._pan_make_picking(warehouse.out_type_id, moves, chosen)
        self.pan_delivery_ids = [*(self.pan_delivery_ids or []), picking.id]

    def _pan_take_back(self, products, moves, lots=None, sure=True):
        """A return of the delivery it left with, to the place it came from.
        ``lots``: how many of which can come back. Not ``sure`` which: the
        return waits for somebody who knows."""
        returns = defaultdict(lambda: defaultdict(list))
        for product, count in products.items():
            unit = product.uom_id
            sent = moves.filtered(
                lambda m, p=product: (
                    m.product_id == p
                    and m.state == "done"
                    and self._pan_count_out(m) > 0
                )
            )
            for move in sent.sorted("id", reverse=True):
                came = moves.filtered(
                    lambda m, sent=move: m.origin_returned_move_id == sent
                )
                free = self._pan_count_out(move) + sum(map(self._pan_count_out, came))
                for line in move.move_line_ids:
                    held = line.product_uom_id._compute_quantity(line.quantity, unit)
                    take = min(count, free, held)
                    if lots is not None:
                        take = min(take, lots.get(line.lot_id, 0))
                    if unit.compare(take, 0) <= 0:
                        continue
                    if lots is not None:
                        lots[line.lot_id] -= take
                    returns[move.picking_id][move, line.location_id].append(
                        (sure and line.lot_id, take, move.location_dest_id)
                    )
                    count, free = count - take, free - take
        for picking, parts in returns.items():
            kind = picking.picking_type_id
            made = [
                {
                    "product_id": move.product_id.id,
                    "product_uom_qty": sum(take for _lot, take, _from in taken),
                    "product_uom": move.product_id.uom_id.id,
                    "location_id": move.location_dest_id.id,
                    "location_dest_id": place.id,
                    "origin_returned_move_id": move.id,
                }
                for (move, place), taken in parts.items()
            ]
            self._pan_make_picking(
                kind.return_picking_type_id or kind,
                made,
                list(parts.values()),
                return_id=picking.id,
            )

    def _pan_make_picking(self, kind, moves, chosen, **vals):
        """``chosen``: for each move the lots it takes, if they are known."""
        company = self.company_id
        picking = (
            self.env["stock.picking"]
            .with_company(company)
            .create(
                {
                    "picking_type_id": kind.id,
                    "partner_id": self.location_id.partner_id.id,
                    "origin": self.name,
                    "location_id": moves[0]["location_id"],
                    "location_dest_id": moves[0]["location_dest_id"],
                    "move_ids": [Command.create(move) for move in moves],
                    **vals,
                }
            )
        )
        chosen = dict(zip(picking.move_ids.sorted("id"), chosen, strict=True))
        picking.action_confirm()
        tracked = picking.move_ids.filtered(lambda m: m.product_id.tracking != "none")
        if any(
            not chosen.get(move) or not all(lot for lot, *_rest in chosen[move])
            for move in tracked
        ):
            # Which serial number it was, the office fills in.
            self._pan_note(
                self.env._("%s waits for the lot or serial numbers.", picking.name)
            )
            return picking
        for move in picking.move_ids:
            if move in tracked:
                self._pan_take_lots(move, chosen[move])
            else:
                move.quantity = move.product_uom_qty
            # Not where a putaway rule would have it.
            move.move_line_ids.location_dest_id = move.location_dest_id
            move.picked = True
        picking.with_context(skip_sms=True, skip_backorder=True).button_validate()
        return picking
