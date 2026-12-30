# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged
from odoo.tests.common import HttpCase, JsonRpcException
from odoo.tools import mute_logger

from .common import WorksheetCase

MODELS = (
    "pan.fsm.worksheet",
    "pan.fsm.worksheet.answer",
    "pan.fsm.worksheet.choice",
    "pan.fsm.worksheet.template",
    "pan.fsm.worksheet.question",
    "pan.fsm.worksheet.option",
)


class TestRights(WorksheetCase):
    def test_a_technician_has_their_own(self):
        mine = self.worksheet(self.order(person=self.tech))
        theirs = self.worksheet(self.order(person=self.other))
        Sheet = self.env["pan.fsm.worksheet"].with_user(self.tech_user)
        self.assertEqual(Sheet.search([]) & (mine | theirs), mine)
        for record in (
            theirs,
            theirs.answer_ids[1],
            theirs.answer_ids.choice_ids[0],
        ):
            with self.assertRaises(AccessError):
                record.with_user(self.tech_user).read(["display_name"])
        with self.assertRaises(AccessError):
            self.answer(theirs, "Remarks").with_user(self.tech_user).value_text = "x"
        with self.assertRaises(AccessError):
            self.worksheet(theirs.order_id, user=self.tech_user)
        with self.assertRaises(AccessError):
            mine.with_user(self.tech_user).unlink()
        own = self.worksheet(mine.order_id, user=self.tech_user)
        own.unlink()

    def test_what_is_sent_along_is_not_taken(self):
        """A worksheet with easier questions, or with somebody else's answers."""
        order = self.order(person=self.tech)
        sheet = (
            self.env["pan.fsm.worksheet"]
            .with_user(self.tech_user)
            .with_context(pan_worksheet_import=True)
            .create(
                {
                    "order_id": order.id,
                    "template_id": self.template.id,
                    "name": "Mine",
                    "answer_ids": [(0, 0, {"name": "Fine", "question_type": "check"})],
                }
            )
        )
        self.assertEqual(sheet.name, "Boiler check")
        self.assertEqual(len(sheet.answer_ids), 10)
        with self.assertRaises(AccessError):
            sheet.answer_ids[0].copy()
        with self.assertRaises(AccessError):
            sheet.answer_ids[1].unlink()
        with self.assertRaises(UserError):
            order.with_user(self.tech_user).with_context(
                pan_worksheet_import=True
            ).pan_action_sign()

    def test_who_makes_templates(self):
        for user in (self.tech_user, self.planner):
            template = self.template.with_user(user)
            self.assertEqual(template.name, "Boiler check")
            for attempt in (
                lambda t=template: t.write({"name": "x"}),
                lambda t=template: t.question_ids[1].write({"required": False}),
                lambda t=template: t.copy(),
                lambda t=template: t.unlink(),
            ):
                with self.assertRaises(AccessError):
                    attempt()
        manager = new_test_user(
            self.env, login="boss", groups="fieldservice.group_fsm_manager"
        )
        self.template.with_user(manager).copy().unlink()

    def test_companies(self):
        other = self.env["res.company"].create({"name": "B"})
        theirs = self.template.copy({"company_id": other.id, "name": "Of B"})
        order = self.env["fsm.order"].create(
            {"location_id": self.location.id, "company_id": other.id}
        )
        sheet = self.worksheet(order, theirs)
        for record in (
            theirs,
            theirs.question_ids[0],
            theirs.question_ids.option_ids[0],
            sheet,
            sheet.answer_ids[0],
            sheet.answer_ids.choice_ids[0],
        ):
            self.assertFalse(
                record.with_user(self.planner).search([("id", "=", record.id)])
            )
        with self.assertRaises(UserError):
            self.worksheet(self.order(), theirs)

    def test_the_add_dialog_is_ones_own(self):
        order = self.order(person=self.tech)
        action = self.as_tech(order).pan_action_add_worksheet()
        asked = self.env[action["res_model"]].browse(action["res_id"])
        with self.assertRaises(AccessError):
            asked.with_user(self.other_user).action_add()
        with self.assertRaises(AccessError):
            self.env[asked._name].with_user(self.other_user).create(
                {"order_id": order.id}
            )


@tagged("post_install", "-at_install")
class TestOverRpc(HttpCase, WorksheetCase):
    def call(self, model, method, *args, **kwargs):
        return self.make_jsonrpc_request(
            "/web/dataset/call_kw",
            {"model": model, "method": method, "args": args, "kwargs": kwargs},
        )

    def refused(self, *args, **kwargs):
        with (
            mute_logger("odoo.http"),
            self.assertRaises(JsonRpcException, msg=args) as said,
        ):
            self.call(*args, **kwargs)
        self.assertRegex(str(said.exception), "AccessError|UserError|MissingError")

    def test_nothing_for_portal_and_a_plain_employee(self):
        sheet = self.worksheet()
        for login, group in (("p", "base.group_portal"), ("e", "base.group_user")):
            new_test_user(self.env, login=login * 4, password=login * 8, groups=group)
            self.authenticate(login * 4, login * 8)
            for model in MODELS:
                with self.subTest(login=login, model=model):
                    self.refused(model, "search_read", [], ["display_name"])
            self.refused(sheet._name, "pan_action_remove", sheet.ids)

    def test_a_technician(self):
        self.tech_user.password = "tech-password"
        mine = self.worksheet(self.order(person=self.tech))
        theirs = self.worksheet(self.order(person=self.other))
        self.authenticate("tech", "tech-password")
        Answer = "pan.fsm.worksheet.answer"
        serial = self.answer(mine, "Serial number")
        self.assertTrue(self.call(Answer, "write", serial.ids, {"value_text": "SN"}))
        self.assertEqual(serial.value_text, "SN")
        self.refused(Answer, "write", serial.ids, {"required": False})
        self.refused(Answer, "create", {"worksheet_id": mine.id, "name": "x"})
        self.refused(Answer, "unlink", serial.ids)
        other = self.answer(theirs, "Serial number")
        self.refused(Answer, "read", other.ids, ["value_text"])
        self.refused(Answer, "write", other.ids, {"value_text": "x"})
        self.refused(
            "fsm.order",
            "write",
            theirs.order_id.ids,
            {"pan_worksheet_answer_ids": [[1, other.id, {"value_text": "x"}]]},
        )
        # Through their own order to an answer of somebody else.
        self.refused(
            "fsm.order",
            "write",
            mine.order_id.ids,
            {"pan_worksheet_answer_ids": [[1, other.id, {"value_text": "x"}]]},
        )
        self.refused("pan.fsm.worksheet", "pan_action_remove", mine.ids)
        self.refused("pan.fsm.worksheet.template", "write", [self.template.id], {})
        self.refused("fsm.order", "pan_action_finish_unsigned", mine.order_id.ids)
        self.assertFalse(other.value_text)
