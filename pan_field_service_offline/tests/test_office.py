# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import PNG, OfflineCase, Phone


@tagged("post_install", "-at_install")
class TestOffice(OfflineCase):
    """What the office or a colleague changed meanwhile is not lost without a word."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech, description="<p>Leaks</p>")
        self.product = self.env["product.product"].create({"name": "Pump"})

    def test_notes_of_somebody_else(self):
        phone = Phone(self, self.job)
        self.job.with_user(self.planner).resolution = "<p>Of the office</p>"
        answer = phone.send("notes", text="Mine")
        self.refused(answer, "Somebody else")
        self.assertEqual(answer["theirs"]["text"], "Of the office")
        self.assertIn("Of the office", str(self.job.resolution))
        # Use mine, of what they saw.
        phone.does("notes", text="Mine", read=answer["theirs"]["read"])
        self.assertIn("Mine", str(self.job.resolution))
        # And then theirs is mine.
        phone.does("notes", text="Mine and more")
        phone.does("sign", signature=PNG, name="Ada")

    def test_changed_again_after_they_chose(self):
        phone = Phone(self, self.job)
        self.job.resolution = "<p>First</p>"
        read = phone.send("notes", text="Mine")["theirs"]["read"]
        self.job.resolution = "<p>Second</p>"
        answer = phone.send("notes", text="Mine", read=read)
        self.assertEqual(answer["theirs"]["text"], "Second")

    def test_a_signature_covers_what_they_saw(self):
        for words, change in {
            "The request": {"description": "<p>Something else</p>"},
            "What was done": {"resolution": "<p>Of the office</p>"},
            "Materials": {
                "pan_material_ids": [(0, 0, {"product_id": self.product.id})]
            },
            "Photos": {"pan_photo_ids": [(0, 0, {"image_1920": PNG})]},
        }.items():
            job = self.order(person=self.tech, description="<p>Leaks</p>")
            phone = Phone(self, job)
            job.write(change)
            self.refused(phone.send("sign", signature=PNG, name="Ada"), words)
            self.assertFalse(job.signature)
            phone.read()
            phone.does("sign", signature=PNG, name="Ada")

    def test_own_changes_are_nobody_elses(self):
        phone = Phone(self, self.job)
        phone.does("start")
        phone.does("notes", text="One")
        line = {"line": "line-0010", "product": self.product.id, "quantity": 1}
        phone.does("material", **line)
        phone.does("photo", line="photo-010", name="", image=PNG)
        phone.does("stop")
        phone.does("sign", signature=PNG, name="Ada")
        phone.does("unsign")
        phone.does("notes", text="Two")
        phone.does("sign", signature=PNG, name="Ada")
        phone.does("finish")

    def test_in_between_my_own_changes(self):
        """The office wrote after the first of mine came in and before the second."""
        phone = Phone(self, self.job)
        phone.does("notes", text="One")
        self.job.pan_material_ids = [(0, 0, {"product_id": self.product.id})]
        phone.does("notes", text="Two")
        self.refused(phone.send("sign", signature=PNG, name="Ada"), "Materials")

    def test_two_phones_of_one_person(self):
        one, two = Phone(self, self.job), Phone(self, self.job)
        one.does("notes", text="On the first")
        answer = two.send("notes", text="On the second")
        self.assertEqual(answer["theirs"]["text"], "On the first")
        line = {"product": self.product.id, "quantity": 1}
        one.does("material", line="line-0011", **line)
        two.does("material", line="line-0012", **line)
        self.assertEqual(len(self.job.pan_material_ids), 2)
        self.refused(two.send("sign", signature=PNG, name="Ada"), "Materials")

    def test_signed_meanwhile(self):
        phone = Phone(self, self.job)
        self.job.write({"signature": PNG, "signed_by": "Bea"})
        for kind, data in {
            "start": {},
            "notes": {"text": "More"},
            "sign": {"signature": PNG, "name": "Ada"},
            "photo": {"line": "photo-011", "name": "", "image": PNG},
        }.items():
            self.assertTrue(phone.send(kind, **data).get("refused"), kind)
        self.assertEqual(self.job.signed_by, "Bea")

    def test_a_quantity_of_somebody_else(self):
        self.job.pan_material_ids = [(0, 0, {"product_id": self.product.id})]
        phone = Phone(self, self.job)
        [line] = phone.shown["materials"]
        self.job.pan_material_ids.quantity = 5
        for kind in "quantity", "remove":
            answer = phone.send(kind, line=line["key"], was=1, quantity=3)
            self.refused(answer, "how many")
        self.assertEqual(self.job.pan_material_ids.quantity, 5)
        self.job.pan_material_ids.unlink()
        answer = phone.send("quantity", line=line["key"], was=1, quantity=3)
        self.refused(answer, "away")

    def test_two_companies(self):
        company = self.env["res.company"].create({"name": "Second"})
        self.tech_user.company_ids += company
        self.job.company_id = company
        phone = Phone(self, self.job)
        phone.does("notes", text="In the second company")
