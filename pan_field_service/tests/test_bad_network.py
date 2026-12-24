# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import UserError
from odoo.tools import mute_logger

from .common import PNG, FieldServiceCase


class TestBadNetwork(FieldServiceCase):
    """What was sent arrived, the answer did not: the phone sends it again."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.make_employees()
        cls.valve = cls.env["product.product"].create(
            {"name": "Valve", "type": "consu", "list_price": 12}
        )

    def setUp(self):
        super().setUp()
        self.job = self.as_tech(self.order(person=self.tech))

    def new(self, model, **values):
        """A line as the screen makes it, with the key it gets there."""
        key = self.env[model].with_user(self.tech_user).default_get(["pan_key"])
        return Command.create({**key, **values})

    def filled_in(self):
        return {
            "resolution": "<p>New valve</p>",
            "pan_material_ids": [
                self.new("pan.fsm.material", product_id=self.valve.id, quantity=2)
            ],
            "pan_photo_ids": [
                self.new("pan.fsm.photo", name="The valve", image_1920=PNG.decode())
            ],
        }

    def test_sent_again_is_there_once(self):
        vals = self.filled_in()
        self.job.write(vals)
        self.job.write(vals)
        self.assertEqual(self.job.pan_material_ids.quantity, 2)
        self.assertEqual(len(self.job.pan_photo_ids), 1)
        # Changed on the screen in between: the last one counts.
        vals["pan_material_ids"][0][2]["quantity"] = 3
        self.job.write(vals)
        self.assertEqual(self.job.pan_material_ids.quantity, 3)

    def test_two_of_the_same_product(self):
        for _i in range(2):
            self.job.write(self.filled_in())
        self.assertEqual(self.job.pan_material_ids.mapped("quantity"), [2, 2])
        self.assertEqual(len(self.job.pan_photo_ids), 2)

    def test_sent_again_at_the_same_moment(self):
        line = self.filled_in()["pan_material_ids"][0][2]
        lines = self.env["pan.fsm.material"]
        lines.create({**line, "order_id": self.job.id})
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            lines.create({**line, "order_id": self.job.id})

    def test_the_signature_sent_again(self):
        vals = {
            **self.filled_in(),
            "signature": PNG.decode(),
            "signed_by": "Ada Lovelace",
        }
        with self.at("2026-12-10 09:00:00"):
            self.job.write(vals)
        with self.at("2026-12-10 09:01:00"):
            self.job.write(vals)
            self.assertEqual(self.job.signed_on, datetime(2026, 12, 10, 9))
            self.job.pan_action_finish()
        self.assertTrue(self.job.is_closed)
        self.assertEqual(len(self.job.pan_material_ids), 1)

    def test_something_else_is_still_refused(self):
        vals = {**self.filled_in(), "signature": PNG.decode(), "signed_by": "Ada"}
        self.job.write(vals)
        vals["pan_material_ids"][0][2]["quantity"] = 9
        with self.assertRaisesRegex(UserError, "The customer signed"):
            self.job.write(vals)
        vals = {"resolution": "<p>Something else</p>", "signature": PNG.decode()}
        with self.assertRaisesRegex(UserError, "The customer signed"):
            self.job.write(vals)

    def test_start_again(self):
        with self.at("2026-12-10 08:00:00"):
            self.job.pan_action_start()
        with self.at("2026-12-10 08:05:00"):
            self.assertTrue(self.job.pan_action_start())
        clock = self.job.sudo().pan_clock_ids
        self.assertEqual(clock.started_at, datetime(2026, 12, 10, 8))

    def test_stop_again(self):
        with self.at("2026-12-10 08:00:00"):
            self.job.pan_action_start()
        with self.at("2026-12-10 09:00:00"):
            self.job.pan_action_stop()
        with self.at("2026-12-10 09:05:00"):
            said = self.job.pan_action_stop()
        # It closes, which reads the order again, so Start is there.
        self.assertEqual(said["params"]["next"]["type"], "ir.actions.act_window_close")
        self.assertAlmostEqual(self.job.pan_duration, 1.0)
