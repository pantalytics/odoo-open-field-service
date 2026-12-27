# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, tagged

from .test_material import MaterialCase

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestLots(MaterialCase):
    def setUp(self):
        super().setUp()
        _logger.info("pan_field_service branch: lots %s", "on" if self.stock else "off")

    def have(self, name, count=1, place=None, product=None):
        product = product or self.pump
        lot = self.env["stock.lot"].create({"name": name, "product_id": product.id})
        self.env["stock.quant"]._update_available_quantity(
            product, place or self.place, count, lot_id=lot
        )
        return lot

    def tracked(self, kind):
        if not self.stock:
            self.skipTest("Inventory is not installed")
        self.pump.tracking = kind
        self.warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.env.company.id)], limit=1
        )
        self.place = self.warehouse.lot_stock_id
        return self.order(person=self.tech)

    def number(self, order, name, quantity=1):
        material = self.used(order, self.pump, quantity)
        material.lot_name = name
        return material

    def left(self, lot):
        return sum(
            self.env["stock.quant"]
            .search([("lot_id", "=", lot.id), ("location_id.usage", "=", "internal")])
            .mapped("quantity")
        )

    def pickings(self, order):
        return self.env["stock.picking"].search(
            [("move_ids.product_id", "=", self.pump.id)], order="id"
        )

    def test_without_inventory(self):
        """The number is text, and nothing asks for it."""
        order = self.order(person=self.tech)
        material = self.used(order, self.pump, 1)
        self.assertFalse(material.lot_type)
        self.assertFalse(order.pan_has_lots)
        material.lot_name = "  A1 \n"
        self.assertEqual(material.lot_name, "A1")
        names = self.env["pan.fsm.material"].with_user(self.tech_user)
        self.assertEqual(names.pan_lots(order.id, self.pump.id), [])

    def test_what_was_chosen_leaves(self):
        order = self.tracked("serial")
        s1, s2 = self.have("S1"), self.have("S2")
        self.assertTrue(self.number(order, "S2").lot_type)
        self.assertTrue(order.pan_has_lots)
        order.action_complete()
        self.assertEqual((self.left(s1), self.left(s2)), (1, 0))
        self.assertEqual(self.pickings(order).state, "done")

    def test_the_wrong_number(self):
        order = self.tracked("serial")
        s1, s2 = self.have("S1"), self.have("S2")
        material = self.number(order, "S1")
        order.action_complete()
        material.lot_name = "S2"
        self.assertEqual((self.left(s1), self.left(s2)), (1, 0))
        material.unlink()
        self.assertEqual((self.left(s1), self.left(s2)), (1, 1))
        self.assertEqual(set(self.pickings(order).mapped("state")), {"done"})

    def test_a_lot(self):
        order = self.tracked("lot")
        a, b = self.have("A", 10), self.have("B", 10)
        first, second = self.number(order, "A", 4), self.number(order, "B", 2)
        order.action_complete()
        self.assertEqual((self.left(a), self.left(b)), (6, 8))
        first.quantity = 1
        second.quantity = 5
        self.assertEqual((self.left(a), self.left(b)), (9, 5))
        order.action_cancel()
        self.assertEqual((self.left(a), self.left(b)), (10, 10))

    def test_a_number_nobody_knows_waits(self):
        order = self.tracked("serial")
        s1 = self.have("S1")
        self.number(order, "S1")
        unknown = self.number(order, "typo")
        order.action_complete()
        self.assertEqual(self.left(s1), 0)
        done, waiting = self.pickings(order)
        self.assertEqual(done.state, "done")
        self.assertNotIn(waiting.state, ("done", "cancel"))
        self.assertEqual(waiting.move_ids.product_uom_qty, 1)
        # Corrected: it leaves, and nothing waits.
        s2 = self.have("S2")
        unknown.lot_name = "S2"
        self.assertEqual(self.left(s2), 0)
        self.assertEqual(waiting.state, "cancel")

    def test_filled_in_by_the_office(self):
        """What the office chose on the delivery is right for a line without."""
        order = self.tracked("serial")
        s1 = self.have("S1")
        material = self.used(order, self.pump, 1)
        order.action_complete()
        waiting = self.pickings(order)
        waiting.move_ids.move_line_ids.unlink()
        waiting.move_ids.move_line_ids = [
            (
                0,
                0,
                {
                    "product_id": self.pump.id,
                    "lot_id": s1.id,
                    "quantity": 1,
                    "location_id": self.place.id,
                    "location_dest_id": waiting.location_dest_id.id,
                    "picking_id": waiting.id,
                },
            )
        ]
        waiting.move_ids.picked = True
        waiting.button_validate()
        self.assertEqual(self.left(s1), 0)
        material.lot_name = "S1"
        self.assertEqual(self.pickings(order), waiting)
        self.assertEqual(self.left(s1), 0)

    def test_one_piece_per_serial(self):
        order = self.tracked("serial")
        material = self.number(order, "S1")
        with self.assertRaises(ValidationError):
            material.quantity = 2
        with self.assertRaises(ValidationError):
            self.number(order, "S1")
        with Form(material) as form:
            form.quantity = 1
        self.assertFalse(self.number(order, "S2").copy({"order_id": order.id}).lot_name)

    def test_another_product(self):
        order = self.tracked("serial")
        material = self.number(order, "S1")
        material.product_id = self.hose
        self.assertFalse(material.lot_name)

    def test_the_catalog_makes_a_line_per_number(self):
        order = self.tracked("serial")
        self.number(order, "S1")
        self.as_tech(order)._update_order_line_info(self.pump.id, 3, pan_known=[1])
        lines = order.pan_material_ids
        self.assertEqual(lines.mapped("quantity"), [1, 1, 1])
        self.as_tech(order)._update_order_line_info(self.pump.id, 1, pan_known=[3])
        self.assertEqual(order.pan_material_ids.lot_name, "S1")

    def test_from_the_van(self):
        order = self.tracked("serial")
        if "property_warehouse_id" not in self.env["res.users"]._fields:
            self.skipTest("No warehouse per user")
        van = self.env["stock.warehouse"].create({"name": "Van", "code": "VAN"})
        self.tech_user.property_warehouse_id = van
        there = self.have("S-van", place=van.lot_stock_id)
        here = self.have("S-main")
        names = self.env["pan.fsm.material"].with_user(self.tech_user)
        self.assertEqual(names.pan_lots(order.id, self.pump.id), ["S-van"])
        info = self.as_tech(order)._get_product_catalog_order_line_info(self.pump.ids)
        self.assertEqual(info[self.pump.id]["onHand"], 1)
        self.number(order, "S-van")
        self.assertEqual(names.pan_lots(order.id, self.pump.id), [])
        # Picked up at the depot this morning.
        self.number(order, "S-main")
        order.action_complete()
        self.assertEqual((self.left(there), self.left(here)), (0, 0))
        self.assertEqual(
            self.pickings(order).picking_type_id.warehouse_id, van | self.warehouse
        )

    def test_whose_numbers(self):
        self.tracked("serial")
        theirs = self.order(person=self.other)
        names = self.env["pan.fsm.material"].with_user(self.tech_user)
        with self.assertRaises(AccessError):
            names.pan_lots(theirs.id, self.pump.id)
