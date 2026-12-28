# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
from unittest.mock import patch

from PIL import Image

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..models import fsm_order_take
from .common import PNG, OfflineCase, Phone


@tagged("post_install", "-at_install")
class TestTake(OfflineCase):
    """What a phone did without a connection goes through the normal buttons."""

    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.product = self.env["product.product"].create({"name": "Pump"})

    def whole_job(self, phone):
        at = self.clock
        return [
            phone.action("start", at=at(9), sent=at(12)),
            phone.action("notes", at=at(9, 30), sent=at(12), text="New pump\nBled it"),
            phone.action(
                "material",
                at=at(9, 40),
                sent=at(12),
                line="line-0001",
                product=self.product.id,
                quantity=2,
            ),
            phone.action(
                "photo", at=at(9, 50), sent=at(12), line="photo-001", name="", image=PNG
            ),
            phone.action("stop", at=at(10, 30), sent=at(12)),
            phone.action("sign", at=at(10, 31), sent=at(12), signature=PNG, name="Ada"),
            phone.action("finish", at=at(10, 32), sent=at(12)),
        ]

    def test_a_whole_job(self):
        with self.at("2026-12-10 08:00:00"):
            phone = Phone(self, self.job)
        actions = self.whole_job(phone)
        with self.at("2026-12-10 12:00:00"):
            for action in actions:
                self.assertEqual(phone.take(action), {"done": True}, action["kind"])
        self.assertTrue(self.job.is_closed)
        self.assertAlmostEqual(self.job.pan_duration, 1.5)
        self.assertEqual(self.job.date_start, self.clock(9))
        self.assertEqual(self.job.date_end, self.clock(10, 30))
        self.assertEqual(self.job.signed_by, "Ada")
        self.assertEqual(self.job.signed_on, self.clock(10, 31))
        self.assertIn("New pump", str(self.job.resolution))
        self.assertEqual(self.job.pan_material_ids.quantity, 2)
        self.assertEqual(self.job.pan_material_ids.product_id, self.product)
        self.assertEqual(len(self.job.pan_photo_ids), 1)
        self.assertFalse(self.job.pan_clock_ids)
        told = " ".join(self.job.message_ids.mapped(lambda m: str(m.body)))
        self.assertIn("without a connection", told)

    def test_all_of_it_twice_is_once(self):
        """The answer got lost on the way, each time."""
        with self.at("2026-12-10 08:00:00"):
            phone = Phone(self, self.job)
        actions = self.whole_job(phone)
        with self.at("2026-12-10 12:00:00"):
            for action in actions:
                self.assertEqual(phone.take(action), {"done": True})
                self.assertEqual(phone.take(action), {"done": True})
            for action in actions:
                self.assertEqual(phone.take(action), {"done": True})
        self.assertAlmostEqual(self.job.pan_duration, 1.5)
        self.assertEqual(len(self.job.pan_photo_ids), 1)
        self.assertEqual(self.job.pan_material_ids.quantity, 2)
        log = self.env["pan.fsm.offline.action"].search([])
        self.assertEqual(len(log), len(actions))

    def test_the_same_key_of_somebody_else_is_another_action(self):
        self.job.write({"person_ids": [(4, self.other.id)]})
        mine = Phone(self, self.job)
        theirs = Phone(self, self.job, self.other_user)
        mine.does("start", key="same-key-1")
        theirs.does("start", key="same-key-1")
        self.assertEqual(len(self.job.pan_clock_ids), 2)

    def test_what_is_refused_leaves_nothing_and_can_be_sent_again(self):
        phone = Phone(self, self.job)
        action = phone.action("finish")
        self.refused(phone.take(action), "sign")
        self.assertFalse(self.env["pan.fsm.offline.action"].search([]))
        self.job.write({"signature": PNG, "signed_by": "Ada"})
        self.assertEqual(phone.take(action), {"done": True})
        self.assertTrue(self.job.is_closed)

    def test_an_error_half_way_leaves_nothing(self):
        phone = Phone(self, self.job)
        with (
            patch.object(
                type(self.job),
                "_pan_offline_check_others",
                side_effect=AccessError("Half way"),
            ),
            self.at("2026-12-10 10:00:00"),
        ):
            phone.does("start", at=self.clock(9))
            answer = phone.send("unsigned", reason="Nobody home")
        self.refused(answer, "Half way")
        self.assertTrue(self.job.pan_clock_ids)
        self.assertFalse(self.job.is_closed)

    def test_somebody_elses_order(self):
        """No word about whether it is there."""
        phone = Phone(self, self.job)
        phone.user = self.other_user
        there = phone.send("start")
        nowhere = phone.send("start", order=2**31 - 1)
        self.assertEqual(there, nowhere)
        self.assertTrue(there["gone"])
        self.refused(there, "not yours")
        self.assertFalse(self.job.pan_clock_ids)

    def test_taken_from_me_meanwhile(self):
        phone = Phone(self, self.job)
        self.job.person_id = self.other
        self.job.person_ids = self.other
        for kind, data in {"notes": {"text": "Mine"}, "start": {}}.items():
            self.refused(phone.send(kind, **data), "not yours any more")
        self.assertFalse(self.job.resolution)

    def test_who_does_not_work_on_orders(self):
        clerk = new_test_user(self.env, login="clerk", groups="base.group_user")
        portal = new_test_user(self.env, login="portal9", groups="base.group_portal")
        action = Phone(self, self.job).action("start")
        for user in clerk, portal:
            orders = self.env["fsm.order"].with_user(user)
            with self.assertRaises(AccessError):
                orders._pan_offline_take(action)
            with self.assertRaises(AccessError):
                orders._pan_offline_data()

    def test_nobody_reads_the_log(self):
        for model in "pan.fsm.offline.action", "pan.fsm.offline.stretch":
            for user in self.tech_user, self.planner:
                with self.assertRaises(AccessError):
                    self.env[model].with_user(user).search([]).read()
                with self.assertRaises(AccessError):
                    self.env[model].with_user(user).create({})

    def test_closed_meanwhile(self):
        phone = Phone(self, self.job)
        self.job.write(
            {"stage_id": self.job._pan_stage("fieldservice.fsm_stage_cancelled").id}
        )
        self.assertTrue(self.job.is_closed)
        line = {"line": "line-0002", "product": self.product.id, "quantity": 1}
        for kind, data in {
            "start": {},
            "notes": {"text": "More"},
            "material": line,
            "photo": {"line": "photo-002", "name": "", "image": PNG},
            "sign": {"signature": PNG, "name": "Ada"},
            "finish": {},
            "unsigned": {"reason": "Away"},
            "cant_do": {"reason": "Away"},
        }.items():
            answer = phone.send(kind, **data)
            self.assertTrue(answer.get("refused"), kind)
        self.assertFalse(self.job.pan_photo_ids or self.job.pan_material_ids)
        self.assertFalse(self.job.resolution)

    def test_without_a_signature_and_not_done(self):
        for hour, kind in (6, "unsigned"), (9, "cant_do"):
            job = self.order(person=self.tech)
            with self.at("2026-12-10 11:00:00"):
                phone = Phone(self, job)
                phone.does("start", at=self.clock(hour))
                self.refused(phone.send(kind, reason=" "), "(?i)why")
                self.assertTrue(job.pan_clock_ids, "the clock stopped all the same")
                phone.does(kind, at=self.clock(hour + 1), reason="Nobody home")
            self.assertFalse(job.pan_clock_ids)
            self.assertAlmostEqual(job.pan_duration, 1)
            if kind == "unsigned":
                self.assertTrue(job.is_closed)
                self.assertEqual(job.pan_unsigned_reason, "Nobody home")

    def test_materials(self):
        phone = Phone(self, self.job)
        line = "line-0003"
        phone.does("material", line=line, product=self.product.id, quantity=1)
        phone.does("quantity", line=line, was=1, quantity=2.5)
        self.assertEqual(self.job.pan_material_ids.quantity, 2.5)
        phone.does("remove", line=line, was=2.5)
        self.assertFalse(self.job.pan_material_ids)

    def test_materials_that_were_there(self):
        self.job.pan_material_ids = [(0, 0, {"product_id": self.product.id})]
        phone = Phone(self, self.job)
        [line] = phone.shown["materials"]
        phone.does("quantity", line=line["key"], was=line["quantity"], quantity=7)
        self.assertEqual(self.job.pan_material_ids.quantity, 7)
        self.refused(phone.send("remove", line=line["key"], was=1), "how many")
        other = self.order(person=self.tech)
        other.pan_material_ids = [(0, 0, {"product_id": self.product.id})]
        foreign = f"id-{other.pan_material_ids.id:07d}"
        self.refused(phone.send("remove", line=foreign, was=1), "away")
        self.assertTrue(other.pan_material_ids)

    def test_a_product_nobody_sells(self):
        phone = Phone(self, self.job)
        self.product.sale_ok = False
        send = {"line": "line-0004", "quantity": 1}
        self.refused(phone.send("material", product=self.product.id, **send), "sold")
        self.refused(phone.send("material", product=2**31 - 1, **send), "sold")

    def test_what_is_typed_is_text(self):
        phone = Phone(self, self.job)
        phone.does("notes", text="<img src=x onerror=alert(1)> & more\nnext")
        self.assertNotIn("<img", str(self.job.resolution))
        phone.read()
        self.assertEqual(
            phone.shown["notes"], "<img src=x onerror=alert(1)> & more\nnext"
        )
        self.assertFalse(phone.shown["notes_rich"])

    def test_notes_with_more_than_text_are_added_to(self):
        self.job.resolution = "<ul><li>Checked</li></ul>"
        phone = Phone(self, self.job)
        self.assertTrue(phone.shown["notes_rich"])
        phone.does("notes", text="Bled it", add=True)
        self.assertIn("<li>Checked</li>", str(self.job.resolution))
        self.assertIn("Bled it", str(self.job.resolution))

    def test_no_photo(self):
        phone = Phone(self, self.job)
        big = io.BytesIO()
        Image.new("RGB", (64, 64)).save(big, "PNG")
        half = base64.b64encode(big.getvalue()[:60]).decode()
        script = base64.b64encode(b"<svg onload='alert(1)'/>").decode()
        for image in ("", "no base64!", script, half, None, 5, ["x"], PNG + "\n<"):
            answer = phone.send("photo", line="photo-003", name="", image=image)
            self.assertTrue(answer.get("refused"), image)
            answer = phone.send("sign", signature=image, name="Ada")
            self.assertTrue(answer.get("refused"), image)
        with patch.object(fsm_order_take, "MOST_PICTURE", 10):
            answer = phone.send("photo", line="photo-003", name="", image=PNG)
        self.refused(answer, "photo")
        self.assertFalse(self.job.pan_photo_ids or self.job.signature)

    def test_no_sense(self):
        phone = Phone(self, self.job)
        good = phone.action("start")
        for change in (
            {"key": "short"},
            {"key": None},
            {"key": "a" * 65},
            {"key": "with spaces!"},
            {"device": 5},
            {"kind": "take"},
            {"kind": "unlink"},
            {"kind": None},
            {"order": "1"},
            {"order": True},
            {"order": -1},
            {"order": 2**40},
            {"data": None},
            {"base": None},
            {"base": {"log": "1", "parts": {}}},
            {"base": {"log": 0, "parts": []}},
            {"base": {"log": -4, "parts": {}}},
            {"at": None},
            {"at": "now"},
            {"at": float("nan")},
            {"at": 1e300},
            {"sent": -5},
            {"sent": True},
        ):
            answer = phone.take({**good, **change})
            self.refused(answer, "cannot read")
        for action in None, [], "start", 5, {}:
            self.refused(phone.take(action), "cannot read")
        for kind, data in (
            ("notes", {}),
            ("notes", {"text": None}),
            ("notes", {"text": "x" * 100001}),
            ("notes", {"text": "a\x00b"}),
            ("material", {"line": "line-0005", "product": self.product.id}),
            ("material", {"line": 1, "product": self.product.id, "quantity": 1}),
            ("material", {"line": "line-0005", "product": [1], "quantity": 1}),
            ("stop", {"stopped_at": "yesterday"}),
            ("sign", {"signature": PNG, "name": 5}),
        ):
            self.refused(phone.send(kind, **data), "cannot read")
        for quantity in -1, True, "3", float("inf"), float("nan"), 1e30:
            line = {"line": "line-0005", "product": self.product.id}
            answer = phone.send("material", quantity=quantity, **line)
            self.refused(answer, "cannot read")
        self.assertFalse(self.job.pan_clock_ids or self.job.pan_material_ids)

    def test_more_than_was_asked_is_not_read(self):
        """Nothing in the data becomes a field of its own accord."""
        phone = Phone(self, self.job)
        line = {"line": "line-0006", "product": self.product.id, "quantity": 1}
        phone.does("material", order_id=5, price_unit=0, company_id=99, **line)
        self.assertEqual(self.job.pan_material_ids.order_id, self.job)
        phone.does("notes", text="Hello", stage_id=1, pan_duration=99)
        self.assertEqual(self.job.pan_duration, 0)
