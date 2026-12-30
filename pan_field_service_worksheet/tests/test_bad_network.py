# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from odoo import Command

from .common import PNG, WorksheetCase


class TestBadNetwork(WorksheetCase):
    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.sheet = self.worksheet(self.job)
        self.mine = self.as_tech(self.job)

    def test_an_answer_sent_again(self):
        photo = self.answer(self.sheet, "Photo of the label")
        tenant = self.answer(self.sheet, "Tenant")
        signed = {"signature": PNG.decode(), "signature_name": "Tom Tenant"}
        vals = {
            "pan_worksheet_answer_ids": [
                Command.update(photo.id, {"photo": PNG.decode()}),
                Command.update(tenant.id, signed),
            ]
        }
        with self.at("2026-12-10 09:00:00"):
            self.mine.write(vals)
        saved = self.env["ir.attachment"].search(
            [("res_model", "=", photo._name), ("res_id", "in", (photo.id, tenant.id))]
        )
        with self.at("2026-12-10 09:05:00"):
            self.mine.write(vals)
        self.assertEqual(tenant.signature_on, datetime(2026, 12, 10, 9))
        self.assertEqual(saved.exists(), saved)

    def test_a_worksheet_of_the_office_sent_again(self):
        order = self.order().with_user(self.planner)
        key = self.env["pan.fsm.worksheet"].default_get(["pan_key"])
        self.assertTrue(key["pan_key"])
        line = Command.create({**key, "template_id": self.template.id})
        for _twice in range(2):
            order.write({"pan_worksheet_ids": [line]})
        self.assertEqual(len(order.pan_worksheet_ids), 1)
