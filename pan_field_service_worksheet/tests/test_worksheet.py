# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
from datetime import date, datetime

from PIL import Image

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form

from .common import PNG, WorksheetCase


class TestAnswers(WorksheetCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.job = cls.env["fsm.order"].create(
            {"location_id": cls.location.id, "person_id": cls.tech.id}
        )

    def setUp(self):
        super().setUp()
        self.mine = self.worksheet(self.job, user=self.tech_user)

    def test_every_type(self):
        self.assertEqual(self.mine.progress, "0/8")
        self.fill(self.mine)
        self.assertEqual(self.mine.progress, "8/8")
        texts = {a.name: a.answer for a in self.mine.answer_ids}
        self.assertEqual(
            texts,
            {
                "Before": "",
                "Valve closed": "Yes",
                "Serial number": "SN 12",
                "Pressure": "2.25 bar",
                "Next visit": "12/10/2027",
                "Condition": "Good",
                "After": "",
                "Photo of the label": "Photo",
                "Remarks": "Clean\nand dry",
                "Tenant": "Signed by Tom Tenant",
            },
        )
        self.assertEqual(
            self.answer(self.mine, "Next visit").value_date, date(2027, 12, 10)
        )

    def test_zero_is_an_answer(self):
        pressure = self.answer(self.mine, "Pressure")
        self.assertFalse(pressure._pan_is_answered() or pressure.out_of_range)
        pressure.value_number = 0
        self.assertTrue(pressure._pan_is_answered())
        self.assertEqual(pressure.answer, "0 bar")
        self.assertTrue(pressure.out_of_range)
        pressure.write({"value_number": 0, "number_filled": False})
        self.assertFalse(pressure._pan_is_answered())
        for nothing in (False, None):
            pressure.value_number = 2
            pressure.write({"value_number": nothing})
            self.assertFalse(pressure._pan_is_answered())
        for nonsense in ("nan", "inf"):
            with self.assertRaises(
                ArithmeticError if nonsense == "inf" else ValueError
            ):
                pressure.value_number = float(nonsense)

    def test_outside_the_limits_is_kept_and_marked(self):
        pressure = self.answer(self.mine, "Pressure")
        for value, out in (
            (1.499999, True),
            (1.5, False),
            (2.5, False),
            (-12345.678, True),
        ):
            pressure.value_number = value
            self.assertEqual(pressure.out_of_range, out, value)
        self.assertEqual(pressure.answer, "-12,345.678 bar")
        self.assertEqual(pressure.limits, "1.5 to 2.5 bar")

    def test_what_does_not_fit_the_question(self):
        other = self.worksheet(self.job)
        for name, vals in (
            ("Valve closed", {"value_text": "Yes"}),
            ("Serial number", {"value_number": 3}),
            ("Pressure", {"value_check": "yes"}),
            ("Next visit", {"photo": PNG}),
            ("Before", {"value_text": "x"}),
            ("Serial number", {"photo": PNG}),
            ("Remarks", {"signature": PNG}),
            # Of the same question on another worksheet.
            ("Condition", {"choice_id": self.answer(other, "Condition").choice_ids[0]}),
        ):
            vals = {k: getattr(v, "id", v) for k, v in vals.items()}
            with (
                self.subTest(question=name),
                self.refused_with(ValidationError, "no answer to"),
            ):
                self.answer(self.mine, name).write(vals)
        with self.assertRaises(ValueError):
            self.answer(self.mine, "Valve closed").value_check = "maybe"
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>'
        html = b"<html><body>Good</body></html>"
        jpeg = io.BytesIO()
        Image.new("RGB", (60, 60), "red").save(jpeg, "JPEG")
        jpeg = jpeg.getvalue()
        png = base64.b64decode(PNG)
        photo = self.answer(self.mine, "Photo of the label")
        photo.photo = base64.b64encode(jpeg)
        for broken in (b"no picture", svg, html, jpeg[:-40], png[: len(png) // 2]):
            with (
                self.subTest(broken=broken[:9]),
                self.refused_with(UserError, "photo cannot be used"),
            ):
                photo.photo = base64.b64encode(broken)

    def test_the_questions_stay_as_they_are(self):
        pressure = self.answer(self.mine, "Pressure")
        other = self.order(person=self.tech)
        for user in (self.tech_user, self.planner):
            for vals in (
                {"required": False},
                {"name": "Easier"},
                {"highest": 9},
                {"question_type": "text"},
                {"signature_on": "2026-01-01 08:00:00"},
                {"worksheet_id": self.worksheet(self.job).id},
            ):
                with self.subTest(vals=vals), self.assertRaises(UserError):
                    pressure.with_user(user).write(vals)
            with self.assertRaises(UserError):
                pressure.with_user(user).update_field_translations(
                    "name", {"en_US": "Easier"}
                )
            for vals in ({"order_id": other.id}, {"name": "x"}):
                with self.subTest(vals=vals), self.assertRaises(UserError):
                    self.mine.with_user(user).write(vals)

    def test_the_moment_of_a_signature_is_the_servers(self):
        tenant = self.answer(self.mine, "Tenant")
        with self.at("2026-12-10 09:00:00"):
            tenant.signature = PNG
            self.assertFalse(tenant._pan_is_answered())
            tenant.signature_name = "Tom Tenant"
        self.assertTrue(tenant._pan_is_answered())
        with self.refused_with(UserError, "Remove the signature first"):
            tenant.signature_name = "Somebody else"
        with self.at("2026-12-10 10:00:00"):
            tenant.write({"signature": PNG, "signature_name": "Tom Tenant"})
        self.assertEqual(tenant.signature_on, datetime(2026, 12, 10, 9))
        tenant.signature = False
        self.assertFalse(tenant.signature_on)

    def test_two_of_the_same(self):
        second = self.worksheet(self.job)
        self.assertEqual(self.mine.display_name, "Boiler check")
        self.assertEqual(second.display_name, "Boiler check 2")
        self.assertEqual((self.mine.number, second.number), (False, "2"))


class TestFinish(WorksheetCase):
    def setUp(self):
        super().setUp()
        self.job = self.order(person=self.tech)
        self.sheet = self.worksheet(self.job)
        self.mine = self.as_tech(self.job)

    def test_required_first(self):
        self.run_clock(self.job, self.tech_user, "2026-12-10 08:00:00")
        ask = "Boiler check: Valve closed, Pressure"
        with self.at("2026-12-10 09:00:00"):
            for press in (
                self.mine.pan_action_sign,
                self.mine.pan_action_finish,
                self.mine.pan_action_finish_unsigned,
                lambda: self.mine._pan_finish_unsigned("Nobody home"),
                lambda: self.sign(self.job),
                lambda: self.job.with_user(self.planner).pan_action_sign_office(),
            ):
                with self.refused_with(UserError, ask):
                    press()
            self.assertFalse(self.mine.is_closed or self.mine.pan_signed)
            self.assertTrue(self.mine.pan_timer_running)
            self.answer(self.sheet, "Valve closed").value_check = "no"
            with self.refused_with(UserError, "Boiler check: Pressure"):
                self.mine.pan_action_sign()
            # The last answer and the signature in one save.
            pressure = self.answer(self.sheet, "Pressure")
            self.mine.write(
                {
                    "signature": PNG,
                    "signed_by": "Ada",
                    "pan_worksheet_answer_ids": [
                        (1, pressure.id, {"value_number": 0, "number_filled": True})
                    ],
                }
            )
            self.mine.pan_action_finish()
        self.assertTrue(self.mine.is_closed)

    def test_nothing_to_sign_on_before_that(self):
        self.assertTrue(self.mine.pan_worksheet_missing)
        self.answer(self.sheet, "Valve closed").value_check = "yes"
        self.assertTrue(self.mine.pan_worksheet_missing)
        self.answer(self.sheet, "Pressure").value_number = 2
        self.assertFalse(self.mine.pan_worksheet_missing)

    def test_sign_without_a_clock_reads_nothing_again(self):
        self.fill(self.sheet)
        phone = self.mine.with_context(pan_on_phone=True)
        self.assertEqual(phone.pan_action_sign()["infos"], {"noReload": True})
        self.assertIs(self.mine.pan_action_sign(), True)
        self.run_clock(self.job, self.tech_user, "2026-12-10 08:00:00")
        with self.at("2026-12-10 09:00:00"):
            self.assertIs(phone.pan_action_sign(), True)
            self.assertFalse(self.mine.pan_timer_running)

    def test_the_office_completes_without(self):
        self.job.with_user(self.planner).pan_action_complete()
        self.assertTrue(self.job.is_closed)

    def test_without_worksheets_nothing_is_asked(self):
        self.sheet.unlink()
        self.sign(self.job).pan_action_finish()
        self.assertTrue(self.job.is_closed)


class TestOnAnOrder(WorksheetCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pump = cls.template.copy({"name": "Pump check"})
        cls.maintenance, cls.repair = cls.env["fsm.order.type"].create(
            [
                {
                    "name": "Maintenance",
                    "pan_worksheet_template_ids": [(6, 0, cls.template.ids)],
                },
                {
                    "name": "Repair",
                    "pan_worksheet_template_ids": [(6, 0, cls.pump.ids)],
                },
            ]
        )

    def names(self, order):
        return order.pan_worksheet_ids.mapped("name")

    def test_the_worksheets_of_its_type(self):
        order = self.order(type=self.maintenance.id).with_user(self.planner)
        self.assertEqual(self.names(order), ["Boiler check"])
        order.type = self.repair
        self.assertEqual(self.names(order), ["Pump check"])
        self.answer(order.pan_worksheet_ids, "Serial number").value_text = "SN 1"
        order.type = self.maintenance
        self.assertEqual(self.names(order), ["Pump check", "Boiler check"])
        order.type = self.maintenance
        order.type = False
        self.assertEqual(self.names(order), ["Pump check"])

    def test_no_worksheet_of_a_type_under_a_signature(self):
        order = self.sign(self.order(person=self.tech))
        order.sudo().type = self.maintenance
        self.assertFalse(order.pan_worksheet_ids)

    def test_archived_or_of_another_company(self):
        self.template.active = False
        self.pump.company_id = self.env["res.company"].create({"name": "B"})
        for kind in (self.maintenance, self.repair):
            self.assertFalse(self.order(type=kind.id).pan_worksheet_ids)

    def test_the_office_adds_one_on_the_form(self):
        order = self.order().with_user(self.planner)
        with Form(order, view="fieldservice.fsm_order_form") as form:
            with form.pan_worksheet_ids.new() as worksheet:
                worksheet.template_id = self.pump.with_user(self.planner)
        self.assertEqual(self.names(order), ["Pump check"])
        self.assertEqual(len(order.pan_worksheet_answer_ids), 10)

    def test_the_technician_adds_one_and_removes_it(self):
        order = self.as_tech(self.order(person=self.tech, type=self.repair.id))
        self.assertTrue(order.pan_can_add_worksheet)
        action = order.pan_action_add_worksheet()
        asked = self.env[action["res_model"]].with_user(self.tech_user)
        asked = asked.browse(action["res_id"])
        self.assertIn(self.template, asked.template_ids)
        self.assertFalse(asked.template_id)
        asked.template_id = self.template
        for _twice in range(2):
            asked.action_add()
        self.assertEqual(self.names(order), ["Pump check", "Boiler check"])
        theirs, own = order.pan_worksheet_ids
        self.assertEqual(
            [w.answer_ids[0].may_remove for w in (theirs, own)], [False, True]
        )
        with self.assertRaises(UserError):
            theirs.pan_action_remove()
        for _twice in range(2):
            own.pan_action_remove()
        self.assertEqual(self.names(order), ["Pump check"])

    def test_the_only_template_is_chosen(self):
        (self.env["pan.fsm.worksheet.template"].search([]) - self.pump).active = False
        order = self.as_tech(self.order(person=self.tech))
        action = order.pan_action_add_worksheet()
        asked = self.env[action["res_model"]].browse(action["res_id"])
        self.assertEqual(asked.template_id, self.pump)

    def test_the_next_visit_asks_the_same_again(self):
        order = self.order(type=self.maintenance.id)
        self.worksheet(order)
        self.worksheet(order, self.pump)
        self.fill(order.pan_worksheet_ids[0])
        gone = self.template.copy({"name": "Old one"})
        self.worksheet(order, gone)
        gone.active = False
        new = order.copy()
        self.assertEqual(
            self.names(new), ["Boiler check", "Boiler check", "Pump check"]
        )
        self.assertEqual(set(new.pan_worksheet_ids.mapped("progress")), {"0/8"})

    def test_two_orders_deleted(self):
        orders = self.order(start=False) | self.order(start=False)
        answers = self.env["pan.fsm.worksheet.answer"]
        for order in orders:
            self.fill(self.worksheet(order))
            answers |= order.pan_worksheet_answer_ids
        files = self.env["ir.attachment"].search(
            [
                ("res_model", "=", answers._name),
                ("res_id", "in", answers.ids),
                ("res_field", "!=", False),
            ]
        )
        self.assertGreaterEqual(len(files), 4)
        orders.unlink()
        self.assertFalse(answers.exists() or files.exists())
        self.template.unlink()
