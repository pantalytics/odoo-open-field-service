# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from lxml import etree

from odoo.exceptions import UserError

from .common import PNG
from .test_two_people import ClockCase


class SignedCase(ClockCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=False))
        cls.pump = cls.env["product.product"].create({"name": "Pump", "type": "consu"})

    def signed(self, done=True, person=None):
        order = self.order(person=person or self.tech, pan_title="Pump leaks")
        self.photo = self.env["pan.fsm.photo"].create(
            {"order_id": order.id, "name": "Before", "image_1920": PNG}
        )
        self.material = self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": self.pump.id, "quantity": 2}
        )
        mine = self.as_tech(order)
        self.run_clock(
            mine, self.tech_user, "2026-12-10 08:00:00", "2026-12-10 09:00:00"
        )
        with self.at("2026-12-10 09:05:00"):
            mine.write(
                {
                    "resolution": "<p>New seal.</p>",
                    "signature": PNG,
                    "signed_by": "Ada Lovelace",
                }
            )
            if done:
                mine.pan_action_finish()
        return order

    def notes(self, order):
        return " ".join(order.sudo().message_ids.mapped("body"))


class TestSignedStaysSigned(SignedCase):
    def test_a_technician_opens_no_signed_order_again(self):
        order = self.as_tech(self.signed())
        stage = self.env.ref("pan_field_service.fsm_stage_in_progress")
        with self.assertRaises(UserError):
            order.stage_id = stage
        self.assertTrue(order.is_closed)

    def test_a_technician_sets_no_stage(self):
        order = self.as_tech(self.order(person=self.tech))
        for stage in ("fsm_stage_completed", "fsm_stage_cancelled"):
            with self.subTest(stage=stage), self.assertRaises(UserError):
                order.stage_id = self.env.ref(f"fieldservice.{stage}")
        with self.assertRaises(UserError):
            order.action_complete()
        self.assertFalse(order.is_closed)

    def test_the_board_of_a_technician_is_to_look_at(self):
        Order = self.env["fsm.order"]
        view = self.env.ref("fieldservice.fsm_order_kanban_view").id
        for user, draggable in ((self.tech_user, "0"), (self.planner, None)):
            arch = Order.with_user(user).get_view(view, "kanban")["arch"]
            with self.subTest(user=user.name):
                self.assertEqual(
                    etree.fromstring(arch).get("records_draggable"), draggable
                )

    def test_every_field_of_a_done_order(self):
        order = self.as_tech(self.signed())
        for vals in (
            {"signed_on": "2026-12-01 08:00:00"},
            {"pan_unsigned_reason": "Nobody home"},
            {"pan_title": "Another"},
            {"name": "Another"},
            {"description": "<p>Another</p>"},
            {"todo": "Another"},
            {"resolution": "<p>Another</p>"},
            {"signature": False},
            {"signed_by": "Somebody"},
            {"location_id": self.location.copy().id},
            {"company_id": self.env.company.id},
            {"person_id": self.other.id},
            {"person_ids": [(4, self.other.id)]},
            {"scheduled_date_start": "2026-12-15 08:00:00"},
        ):
            with self.subTest(vals=vals), self.assertRaises(UserError):
                order.write(vals)

    def test_what_hangs_on_a_done_order(self):
        order = self.signed()
        opened = self.as_tech(self.order(person=self.tech, start=False))
        Photo = self.env["pan.fsm.photo"].with_user(self.tech_user)
        Material = self.env["pan.fsm.material"].with_user(self.tech_user)
        photo = {"name": "Later", "image_1920": PNG}
        material = {"product_id": self.pump.id}
        with self.assertRaisesRegex(UserError, "signed"):
            Photo.create({"order_id": order.id, **photo})
        with self.assertRaisesRegex(UserError, "signed"):
            Material.create({"order_id": order.id, **material})
        for record in (
            Photo.create({"order_id": opened.id, **photo}),
            Material.create({"order_id": opened.id, **material}),
        ):
            with self.assertRaisesRegex(UserError, "signed"):
                record.order_id = order
        for record in (self.photo, self.material):
            record = record.with_user(self.tech_user)
            with self.assertRaisesRegex(UserError, "signed"):
                record.order_id = opened
            with self.assertRaisesRegex(UserError, "signed"):
                record.unlink()

    def test_the_timesheet_line_of_a_done_order(self):
        order = self.signed()
        if not self.timesheets:
            return
        self.tech_user.group_ids |= self.env.ref("hr_timesheet.group_hr_timesheet_user")
        line = order.pan_timesheet_ids.with_user(self.tech_user)
        with self.assertRaisesRegex(UserError, "signed"):
            line.unit_amount = 9
        with self.assertRaisesRegex(UserError, "signed"):
            line.unlink()
        line.name = "Work order, pump"
        self.assertAlmostEqual(order.pan_duration, 1)

    def test_no_moment_of_ones_own(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 09:00:00"):
            order.write(
                {
                    "signature": PNG,
                    "signed_by": "Ada",
                    "signed_on": "2026-11-01 08:00:00",
                }
            )
        self.assertEqual(order.signed_on, datetime(2026, 12, 10, 9))

    def test_finish_is_by_the_technician(self):
        order = self.signed()
        message = order.message_ids.filtered("attachment_ids")[:1]
        self.assertEqual(message.author_id, self.tech_user.partner_id)


class TestSignedAndNotFinished(SignedCase):
    def test_nobody_changes_it_under_the_signature(self):
        order = self.signed(done=False)
        for user in (self.tech_user, self.planner):
            mine = order.with_user(user)
            extra = {"order_id": order.id}
            changes = {
                "notes": lambda o=mine: o.write({"resolution": "<p>More</p>"}),
                "name": lambda o=mine: o.write({"signed_by": "Somebody"}),
                "signature": lambda o=mine: o.write({"signature": PNG[:-4] + b"gg=="}),
                "photo": lambda u=user: self.photo.with_user(u).write({"name": "x"}),
                "no photo": lambda u=user: self.photo.with_user(u).unlink(),
                "a photo": lambda u=user, e=extra: (
                    self.env["pan.fsm.photo"]
                    .with_user(u)
                    .create({**e, "name": "y", "image_1920": PNG})
                ),
                "material": lambda u=user: self.material.with_user(u).write(
                    {"quantity": 5}
                ),
                "a material": lambda u=user, e=extra: (
                    self.env["pan.fsm.material"]
                    .with_user(u)
                    .create({**e, "product_id": self.pump.id})
                ),
            }
            for name, change in changes.items():
                with (
                    self.subTest(user=user.name, change=name),
                    self.assertRaisesRegex(UserError, "Remove the signature"),
                ):
                    change()
        with self.assertRaisesRegex(UserError, "Remove the signature"):
            order.with_user(self.planner).pan_duration = 5
        with self.assertRaisesRegex(UserError, "Remove the signature"):
            self.as_tech(order).pan_action_start()

    def test_remove_the_signature_and_sign_again(self):
        order = self.as_tech(self.signed(done=False))
        with self.at("2026-12-10 09:10:00"):
            order.pan_action_remove_signature()
        self.assertFalse(order.signature or order.signed_by or order.signed_on)
        note = order.sudo().message_ids[:1]
        self.assertIn(
            "Tess Technician removed the signature of Ada Lovelace", note.body
        )
        self.assertIn("2026", note.body)
        self.assertEqual(note.author_id, self.tech_user.partner_id)
        self.assertTrue(note.is_internal or note.subtype_id.internal)
        order.resolution = "<p>New seal and hose.</p>"
        self.material.with_user(self.tech_user).quantity = 3
        with self.at("2026-12-10 09:20:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            order.pan_action_finish()
        self.assertEqual(order.signed_on, datetime(2026, 12, 10, 9, 20))
        with self.assertRaisesRegex(UserError, "already closed"):
            order.pan_action_remove_signature()

    def test_the_name_after_the_signature(self):
        order = self.as_tech(self.order(person=self.tech))
        order.signature = PNG
        order.signed_by = "Ada Lovelace"
        order.pan_action_finish()
        self.assertTrue(order.is_closed)


class TestTheOfficeCorrects(SignedCase):
    def test_a_note_with_old_and_new(self):
        order = self.signed().with_user(self.planner)
        before = len(order.message_ids)
        order.resolution = "<p>New hose.</p>"
        self.assertIn("New seal.", order.message_ids[:1].body)
        self.assertIn("New hose.", order.message_ids[:1].body)
        self.assertEqual(order.message_ids[:1].author_id, self.planner.partner_id)
        order.signed_by = "Bea"
        self.assertIn("Ada Lovelace", order.message_ids[:1].body)
        self.assertIn("Bea", order.message_ids[:1].body)
        order.pan_duration = 1.5
        self.assertIn("01:00", order.message_ids[:1].body)
        self.assertIn("01:30", order.message_ids[:1].body)
        material = self.material.with_user(self.planner)
        material.quantity = 3
        self.assertIn("Pump (2)", order.message_ids[:1].body)
        self.assertIn("Pump (3)", order.message_ids[:1].body)
        photo = self.photo.with_user(self.planner)
        photo.name = "After"
        self.assertIn("Before", order.message_ids[:1].body)
        self.assertIn("After", order.message_ids[:1].body)
        self.assertEqual(len(order.message_ids), before + 5)
        material.unlink()
        photo.unlink()
        self.assertEqual(len(order.message_ids), before + 7)
        # The same again is no correction.
        order.write({"resolution": "<p>New hose.</p>", "pan_duration": 1.5})
        self.assertEqual(len(order.message_ids), before + 7)

    def test_no_note_before_done(self):
        order = self.order(person=self.tech).with_user(self.planner)
        before = len(order.message_ids)
        order.resolution = "<p>New seal.</p>"
        self.assertEqual(len(order.message_ids), before)


class TestCantDo(SignedCase):
    def cant(self, order, reason):
        asked = self.as_tech(order).pan_action_cant_do()
        wizard = self.env[asked["res_model"]].with_user(self.tech_user)
        wizard = wizard.browse(asked["res_id"])
        wizard.reason = reason
        return wizard.action_confirm()

    def test_back_to_the_planner(self):
        order = self.env["fsm.order"].with_user(self.planner)
        order = order.create(
            {
                "location_id": self.location.id,
                "person_id": self.tech.id,
                "scheduled_date_start": "2026-12-10 08:00:00",
            }
        )
        self.run_clock(order, self.tech_user, "2026-12-10 08:00:00")
        with self.at("2026-12-10 08:15:00"):
            with self.assertRaisesRegex(UserError, "why"):
                self.cant(order, "  ")
            result = self.cant(order, "The part is missing")
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(order.stage_id, self.env.ref("fieldservice.fsm_stage_new"))
        self.assertFalse(order.person_id or order.scheduled_date_start)
        self.assertFalse(order.pan_timer_running)
        self.assertAlmostEqual(order.pan_duration, 0.25)
        note = order.message_ids.filtered(lambda m: "part is missing" in m.body)
        self.assertIn("Tess Technician", note.body)
        self.assertIn(self.planner.partner_id, note.partner_ids)

    def test_a_colleague_goes_on(self):
        order = self.order(person=self.tech, person_ids=[(4, self.other.id)])
        self.cant(order, "I am ill")
        self.assertEqual(order.person_id, self.other)
        self.assertTrue(order.scheduled_date_start)
