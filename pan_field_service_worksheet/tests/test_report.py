# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.addons.pan_field_service.tests.test_dutch import speak_dutch
from odoo.exceptions import UserError

from .common import PNG, WorksheetCase


class TestReport(WorksheetCase):
    def page(self, order, report="pan_field_service.action_report_work_order"):
        html, _kind = self.env["ir.actions.report"]._render_qweb_html(report, order.ids)
        return etree.HTML(html).xpath("//div[@class='page']")[0]

    def text(self, node):
        return " ".join(" ".join(node.itertext()).split())

    def test_what_the_customer_reads(self):
        order = self.order(person=self.tech)
        sheet = self.worksheet(order)
        self.assertNotIn("Boiler check", self.text(self.page(order)))
        self.answer(sheet, "Pressure").value_number = 3.5
        self.answer(sheet, "Remarks").value_text = "First\nSecond"
        page = self.page(order)
        text = self.text(page)
        self.assertIn(
            "Boiler check Before Pressure 3.5 bar Out of range ( 1.5 to 2.5 bar ) After",
            text,
        )
        self.assertTrue(page.xpath("//td//br[contains(., '')]"))
        for nothing in ("Valve closed", "Serial number", "Tenant", "Turn it right"):
            self.assertNotIn(nothing, text)
        self.fill(sheet)
        page = self.page(order)
        text = self.text(page)
        self.assertNotIn("Out of range", text)
        self.assertIn("Valve closed Yes Serial number SN 12 Pressure 2.25 bar", text)
        self.assertIn("Tom Tenant", text)
        sheets = page.xpath(".//div[hasclass('o_pan_worksheet')]")
        self.assertEqual(len(sheets), 1)
        self.assertEqual(len(sheets[0].xpath(".//img")), 2)

    def test_photos_in_rows_of_three(self):
        template = self.env["pan.fsm.worksheet.template"].create(
            {
                "name": "Photos",
                "question_ids": [
                    (0, 0, {"name": f"Side {n}", "question_type": "photo"})
                    for n in range(1, 6)
                ],
            }
        )
        order = self.order(person=self.tech)
        self.worksheet(order, template).answer_ids.photo = PNG
        rows = self.page(order).xpath(
            ".//div[@class='o_pan_worksheet']//div[hasclass('row')]"
        )
        self.assertEqual([len(row.xpath(".//img")) for row in rows], [3, 2])

    def test_in_the_language_of_the_customer(self):
        speak_dutch(self.env)
        module = self.env.ref("base.module_pan_field_service_worksheet")
        module._update_translations(["nl_NL"])
        dutch = self.template.with_context(lang="nl_NL")
        dutch.name = "Ketelcontrole"
        for question, name in zip(
            dutch.question_ids,
            "Vooraf|Klep dicht|Serienummer|Druk|Volgend bezoek|Staat|Achteraf|Foto"
            "|Opmerkingen|Huurder".split("|"),
            strict=True,
        ):
            question.name = name
        dutch.question_ids.option_ids[1].name = "Slecht"
        self.customer.lang = "nl_NL"
        order = self.order(person=self.tech)
        sheet = self.worksheet(order, user=self.tech_user)
        self.fill(sheet)
        self.answer(sheet, "Pressure").value_number = 2.75
        condition = self.answer(sheet, "Condition")
        condition.choice_id = condition.choice_ids[1]
        text = self.text(self.page(order))
        for words in (
            "Ketelcontrole Vooraf Klep dicht Ja Serienummer SN 12",
            "Druk 2,75 bar Buiten de grenzen ( 1,5 tot 2,5 bar )",
            "Volgend bezoek 10-12-2027 Staat Slecht Achteraf",
        ):
            self.assertIn(words, text)
        self.assertNotIn("Boiler", text)
        # The technician works in English.
        self.assertEqual(sheet.with_user(self.tech_user).name, "Boiler check")
        # Another word in the template later is not another word on this one.
        dutch.question_ids[1].name = "Kraan dicht"
        self.assertIn("Klep dicht", self.text(self.page(order)))

    def test_an_empty_one_on_paper(self):
        action = self.template.pan_action_preview()
        text = self.text(self.page(self.template, action["report_name"]))
        for words in (
            "Valve closed *",
            "Turn it right",
            "1.5 to 2.5 bar",
            "Good",
            "Name",
        ):
            self.assertIn(words, text)

    def test_a_long_text_and_a_long_word(self):
        """A row of a table is cut in two at the end of a page."""
        order = self.order(person=self.tech)
        sheet = self.worksheet(order)
        remarks = "\n".join(["A line of text. " * 60, "", "x" * 900])
        self.answer(sheet, "Remarks").value_text = remarks
        self.answer(sheet, "Serial number").value_text = "y" * 200
        page = self.page(order)
        parts = page.xpath("//div[contains(@style, 'min-height: 1em')]")
        self.assertGreater(len(parts), 5)
        self.assertTrue(all(len(self.text(part)) <= 420 for part in parts))
        self.assertIn("break-word", page.xpath("//table[.//td//span]/@style")[-1])

    def test_a_signature_without_a_name(self):
        order = self.order(person=self.tech)
        sheet = self.worksheet(order)
        self.fill(sheet)
        tenant = self.answer(sheet, "Tenant")
        tenant.write({"signature": False, "signature_name": False})
        tenant.signature = PNG
        self.assertFalse(tenant.required)
        self.assertTrue(order.pan_worksheet_missing)
        with self.refused_with(UserError, "Boiler check: Tenant"):
            self.sign(order)
        self.assertTrue(
            self.page(order).xpath("//div[hasclass('o_pan_worksheet_signature')]//img")
        )
