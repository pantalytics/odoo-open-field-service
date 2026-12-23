# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import file_path

from .test_material import MaterialCase


@tagged("post_install", "-at_install")
class TestStock(MaterialCase):
    """What left the stock is read from the deliveries, whoever changed them.
    Without Inventory there is nothing to test here; CI runs with it."""

    def setUp(self):
        super().setUp()
        if not self.stock:
            self.skipTest("Inventory is not installed")
        self.env.user.group_ids |= self.env.ref("stock.group_stock_manager")

    def done(self, product, quantity):
        order = self.order(person=self.tech)
        material = self.used(order, product, quantity)
        order.action_complete()
        return order, material

    def pickings(self, order):
        domain = [("move_ids.product_id", "in", (self.pump | self.hose).ids)]
        return self.env["stock.picking"].search(domain, order="id")

    def give_back(self, picking, quantity):
        """Return, as somebody does it in Inventory."""
        wizard = self.env["stock.return.picking"].create({"picking_id": picking.id})
        wizard.product_return_moves.quantity = quantity
        back = self.env["stock.picking"].browse(
            wizard.action_create_returns()["res_id"]
        )
        back.move_ids.write({"quantity": quantity, "picked": True})
        back.button_validate()
        return back

    def test_returned_in_inventory(self):
        order, material = self.done(self.pump, 5)
        self.give_back(self.pickings(order), 2)
        self.assertEqual(self.pump.qty_available, -3)
        material.quantity = 3
        self.assertEqual(self.pump.qty_available, -3)
        self.assertEqual(len(self.pickings(order)), 2)
        material.quantity = 2
        self.assertEqual(self.pump.qty_available, -2)

    def waiting(self, quantity):
        self.pump.tracking = "lot"
        order, material = self.done(self.pump, quantity)
        picking = self.pickings(order)
        self.assertNotIn(picking.state, ("done", "cancel"))
        return order, material, picking

    def test_a_waiting_delivery_is_lowered(self):
        order, material, picking = self.waiting(5)
        material.quantity = 3
        self.assertEqual(self.pickings(order), picking)
        self.assertEqual(picking.move_ids.product_uom_qty, 3)
        material.quantity = 0
        self.assertEqual(self.pickings(order), picking)
        self.assertEqual(picking.state, "cancel")

    def test_a_waiting_delivery_that_was_cancelled(self):
        order, material, picking = self.waiting(5)
        picking.action_cancel()
        material.quantity = 3
        rest = self.pickings(order) - picking
        self.assertEqual(rest.picking_type_id, picking.picking_type_id)
        self.assertEqual(rest.move_ids.product_uom_qty, 3)

    def test_a_waiting_delivery_lowered_in_inventory(self):
        order, material, picking = self.waiting(5)
        picking.move_ids.product_uom_qty = 3
        material.quantity = 3
        self.assertEqual(self.pickings(order), picking)
        self.assertEqual(picking.move_ids.product_uom_qty, 3)

    def test_a_part_of_it_was_delivered(self):
        order, material, picking = self.waiting(5)
        lot = self.env["stock.lot"].create({"name": "L1", "product_id": self.pump.id})
        move = picking.move_ids
        move.quantity = 2
        move.move_line_ids.lot_id = lot
        move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        rest = self.pickings(order) - picking
        self.assertEqual(rest.backorder_id, picking)
        # The backorder first, and then what left already comes back.
        material.quantity = 2
        self.assertEqual(rest.state, "cancel")
        self.assertEqual(self.pickings(order), picking | rest)
        material.quantity = 1
        back = self.pickings(order) - picking - rest
        self.assertEqual(back.return_id, picking)
        self.assertEqual(back.move_ids.product_uom_qty, 1)

    def test_a_lot_does_not_hold_up_the_rest(self):
        self.pump.tracking = "lot"
        self.hose.is_storable = True
        order = self.order(person=self.tech)
        self.used(order, self.pump, 1)
        self.used(order, self.hose, 2)
        order.action_complete()
        self.assertEqual(self.hose.qty_available, -2)
        states = {p.move_ids.product_id: p.state for p in self.pickings(order)}
        self.assertEqual(states[self.hose], "done")
        self.assertNotIn(states[self.pump], ("done", "cancel"))

    def test_back_to_where_it_came_from(self):
        order, material = self.done(self.pump, 2)
        out = self.pickings(order)
        stock = out.location_id
        shelf = self.env["stock.location"].create(
            {"name": "Shelf", "location_id": stock.id}
        )
        self.hose.is_storable = True
        self.env["stock.quant"]._update_available_quantity(self.hose, shelf, 5)
        hose = self.used(order, self.hose, 2)
        sent = self.pickings(order) - out
        self.assertEqual(sent.move_line_ids.location_id, shelf)
        # Another warehouse is the default by now.
        warehouse = self.env["stock.warehouse"].search([], limit=1)
        self.env["stock.warehouse"].create(
            {"name": "Van", "code": "VAN", "sequence": warehouse.sequence - 1}
        )
        (material | hose).quantity = 1
        for product, place in ((self.pump, stock), (self.hose, shelf)):
            back = self.env["stock.move"].search(
                [
                    ("product_id", "=", product.id),
                    ("origin_returned_move_id", "!=", False),
                ]
            )
            with self.subTest(product=product.name):
                self.assertEqual(back.state, "done")
                self.assertEqual(back.move_line_ids.location_dest_id, place)

    def test_cancelled_or_deleted_it_comes_back(self):
        order, _material = self.done(self.pump, 2)
        self.assertEqual(self.pump.qty_available, -2)
        order.action_cancel()
        self.assertEqual(self.pump.qty_available, 0)
        order, material = self.done(self.pump, 2)
        material.quantity = 0
        self.assertEqual(self.pump.qty_available, 0)
        material.quantity = 2
        material.unlink()
        self.assertEqual(self.pump.qty_available, 0)
        order, _material = self.done(self.pump, 2)
        # Only a new order can be deleted.
        order.stage_id = self.env.ref("fieldservice.fsm_stage_new")
        order.unlink()
        self.assertEqual(self.pump.qty_available, 0)

    def test_the_update_finds_the_deliveries(self):
        """19.0.1.6.0 did not keep which ones it made."""
        order, material = self.done(self.pump, 5)
        self.give_back(self.pickings(order), 2)
        self.env.flush_all()
        self.env.cr.execute("UPDATE fsm_order SET pan_delivery_ids = NULL")
        self.env.invalidate_all()
        path = file_path("pan_field_service/migrations/19.0.1.6.1/post-migrate.py")
        space = {}
        with open(path) as script:
            exec(compile(script.read(), path, "exec"), space)  # noqa: S102
        space["migrate"](self.env.cr, "19.0.1.6.0")
        material.quantity = 3
        self.assertEqual(self.pump.qty_available, -3)
        self.assertEqual(len(self.pickings(order)), 2)

    def test_moved_to_another_order(self):
        order, material = self.done(self.pump, 2)
        other = self.order(person=self.tech)
        material.order_id = other
        self.assertEqual(self.pump.qty_available, 0)
        other.action_complete()
        self.assertEqual(self.pump.qty_available, -2)

    def test_the_company_of_the_product(self):
        there = self.env["res.company"].create({"name": "There"})
        self.pump.company_id = there
        order = self.order(person=self.tech, company_id=self.env.company.id)
        with self.assertRaises(UserError):
            self.used(order, self.pump, 1)
