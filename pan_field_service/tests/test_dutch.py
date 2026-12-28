# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

import polib
from lxml import etree

from odoo.addons.pan_field_service import own_texts
from odoo.addons.pan_field_service.hooks import speak_own_language
from odoo.exceptions import UserError, ValidationError
from odoo.modules import Manifest
from odoo.tests import new_test_user, tagged
from odoo.tools import file_path, html2plaintext
from odoo.tools.translate import TranslationModuleReader, xml_translate

from .common import PNG, FieldServiceCase

MODULE = "pan_field_service"
ENGLISH = re.compile(
    r"\b(the|you|your|has|been|work order|request|signed|started|finished|time"
    r"|technician|location|photos|thank|assigned|closed|view|sent)\b",
    re.I,
)


def speak_dutch(env):
    env["res.lang"]._activate_lang("nl_NL")
    modules = ["base", "mail", "account", "base_territory", "fieldservice"]
    modules += ["fieldservice_account", MODULE]
    env["ir.module.module"].search([("name", "in", modules)])._update_translations(
        ["nl_NL"]
    )
    env.invalidate_all()


def placeholders(text):
    return sorted(re.findall(r"%\(\w+\)s|%s|\{\{.*?\}\}|t-out=\"[^\"]*\"", text))


def dutch_entries():
    return {
        entry.msgid: entry
        for entry in polib.pofile(file_path(f"{MODULE}/i18n/nl.po"))
        if entry.msgstr and not entry.obsolete and not entry.fuzzy
    }


@tagged("post_install", "-at_install")
class TestDutchComplete(FieldServiceCase):
    def test_every_string_of_ours_has_dutch(self):
        """A new label, error or button without Dutch stops here. Add it to i18n/nl.po."""
        dutch = dutch_entries()
        rows = TranslationModuleReader(self.env.cr, modules=[MODULE])
        # The name of a model on a web form belongs to the app that offers the form.
        rows = [row for row in rows if row[2] != "ir.model,website_form_label"]
        self.assertFalse({row[4] for row in rows} - set(dutch))

    def test_dutch_keeps_the_placeholders(self):
        for folder in ("i18n", "i18n_extra"):
            for entry in polib.pofile(file_path(f"{MODULE}/{folder}/nl.po")):
                self.assertEqual(
                    placeholders(entry.msgid), placeholders(entry.msgstr), entry.msgid
                )

    def test_dutch_for_oca_still_fits(self):
        """What we translate in OCA's screens is still there, word for word."""
        speak_dutch(self.env)
        for entry in polib.pofile(file_path(f"{MODULE}/i18n_extra/nl.po")):
            for place, _line in entry.occurrences:
                kind, where, xml_id = place.split(":", 2)
                record = self.env.ref(xml_id, raise_if_not_found=False)
                self.assertTrue(record, f"{xml_id} is gone")
                name = where.split(",")[1]
                if kind == "model_terms":
                    terms = record._fields[name].get_trans_terms(record[name])
                    self.assertIn(entry.msgid, terms, xml_id)
                if entry.msgid != entry.msgstr:
                    self.assertNotEqual(
                        record.with_context(lang="nl_NL")[name],
                        record.with_context(lang="en_US")[name],
                        f"{xml_id} {name} has no Dutch",
                    )

    def test_our_mails_have_dutch_as_they_are_shipped(self):
        """From the files and not from this database: in Sign the Dutch was made from
        one where somebody had changed a mail, and the mail we ship had none. The same
        for the report and the screens."""
        dutch, found = dutch_entries(), 0
        for path in Manifest.for_addon(MODULE)["data"]:
            if not path.endswith(".xml"):
                continue
            tree = etree.parse(file_path(f"{MODULE}/{path}"))
            for field in tree.iterfind(".//field[@name='body_html']"):
                shipped = (field.text or "") + "".join(
                    etree.tostring(node, encoding="unicode") for node in field
                )
                self.assertIn(shipped.lstrip("\n"), dutch)
            arches = tree.xpath("//template | //field[@name='arch']/*")
            for arch in arches:
                arch.tail = None
                terms = []
                xml_translate(terms.append, etree.tostring(arch, encoding="unicode"))
                terms = {term for term in terms if re.search("[a-zA-Z]", term)}
                found += len(terms)
                self.assertFalse(terms - set(dutch), path)
        self.assertGreater(found, 50)


@tagged("post_install", "-at_install")
class TestDutchForTheReader(FieldServiceCase):
    """The customer reads their language, the technician theirs, the office its own."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speak_dutch(cls.env)
        cls.make_employees()
        cls.customer.write({"name": "Bakkerij Smit", "lang": "nl_NL"})
        cls.location.name = "Bakkerij Smit"
        cls.tech_user.write({"name": "Tess de Boer", "signature": False})
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia de Wit",
            email="pia@example.com",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )

    def message(self, partner, order):
        return self.env["mail.message"].search(
            [
                ("partner_ids", "in", partner.ids),
                ("model", "=", "fsm.order"),
                ("res_id", "=", order.id),
            ],
            order="id desc",
            limit=1,
        )

    def finished(self, **values):
        order = self.order(person=self.tech, pan_title="Oven", **values)
        with self.at("2026-12-10 08:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 09:30:00"):
            mine = self.as_tech(order)
            mine.pan_action_stop()
            mine.write({"signature": PNG, "signed_by": "Jan Smit"})
            mine.pan_action_finish()
        return order

    def report(self, order):
        html, _kind = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        page = etree.HTML(html).xpath("//div[@class='page']")
        return " ".join(" ".join(page[0].itertext()).split())

    def test_the_customer_gets_their_own_language(self):
        """The technician works in English."""
        order = self.finished()
        sent = self.message(self.customer, order)
        self.assertEqual(sent.subject, f"Werkbon {order.name}")
        self.assertIn("getekend door Jan Smit", sent.body)
        self.assertEqual(sent.attachment_ids[:1].name, f"Werkbon {order.name}.pdf")
        mail = self.env["mail.mail"].search([("mail_message_id", "=", sent.id)])
        self.assertTrue(mail)
        for text in mail.mapped("body_html"):
            self.assertNotRegex(html2plaintext(text), ENGLISH)

    def test_the_report_is_the_customers(self):
        order = self.finished()
        order.resolution = "<p>Klep vervangen</p>"
        text = self.report(order)
        for words in ("Werkbon", "Monteur", "Gewerkte tijd", "Uitgevoerd werk"):
            self.assertIn(words, text)
        self.assertIn("Getekend namens de klant", text)
        self.assertIn("Nederland", text)
        self.assertNotRegex(text, ENGLISH)
        self.customer.lang = "en_US"
        text = self.report(order.with_context(lang="nl_NL"))
        self.assertIn("Time worked", text)
        self.assertIn("Netherlands", text)
        self.assertNotIn("Monteur", text)

    def test_a_customer_without_a_language_gets_that_of_the_company(self):
        self.customer.lang = False
        self.env.company.partner_id.lang = "nl_NL"
        self.assertIn("Monteur", self.report(self.order(person=self.tech)))

    def test_an_english_customer_of_a_dutch_technician(self):
        self.tech_user.lang = "nl_NL"
        self.customer.lang = "en_US"
        order = self.finished()
        self.assertEqual(
            self.message(self.customer, order).subject, f"Work order {order.name}"
        )

    def test_the_office_reads_that_nothing_was_mailed(self):
        self.customer.email = False
        order = self.finished()
        self.assertIn("no email address", " ".join(order.message_ids.mapped("body")))

    def test_the_technician_hears_it_in_their_own_language(self):
        self.tech_user.lang = "nl_NL"
        order = self.order().with_user(self.planner)
        order = order.with_context(tracking_disable=False)
        order.write({"person_id": self.tech.id})
        told = self.message(self.tech_user.partner_id, order)
        self.assertIn("Werkbon", told.subject)
        self.assertIn("is voor jou", told.body)
        self.assertIn("Nederland", told.body)
        self.as_tech(order).pan_action_start()
        order.write({"person_id": self.other.id})
        told = self.message(self.tech_user.partner_id, order)
        self.assertIn("Je klok is gestopt", told.body)

    def test_the_planner_reads_why_it_was_not_done(self):
        """The technician works in English, the planner in Dutch."""
        self.planner.lang = "nl_NL"
        order = self.env["fsm.order"].with_user(self.planner)
        order = order.create(
            {"location_id": self.location.id, "person_id": self.tech.id}
        )
        action = self.as_tech(order)._pan_cant_do("Klep ontbreekt")
        self.assertIn("back with the planner", action["params"]["message"])
        note = self.message(self.planner.partner_id, order)
        self.assertIn("Het lukt Tess de Boer niet: Klep ontbreekt", note.body)
        self.assertIn("terug bij de planner", note.body)

    def test_the_invoice_line_is_the_customers(self):
        self.load_a_chart()
        product = self.env["fsm.order"]._pan_hour_product()
        product.list_price = 80
        order = self.finished()
        order._pan_create_invoice(without_tax=True)
        self.assertEqual(
            order.invoice_lines.mapped("name"),
            [f"Werk buitendienst, werkbon {order.name}"],
        )

    def test_a_dutch_technician_reads_dutch(self):
        self.tech_user.lang = "nl_NL"
        order = self.order(person=self.tech)
        mine = self.as_tech(order).with_context(lang="nl_NL")
        view = self.env.ref("pan_field_service.fsm_order_form_mobile")
        arch = mine.get_view(view.id, "form")["arch"]
        shown = re.findall(r'(?:string|placeholder|text)="([^"]*)"', arch)
        self.assertIn("Afronden", shown)
        for text in shown:
            self.assertNotRegex(text, ENGLISH)
        with self.assertRaisesRegex(UserError, "Laat de klant tekenen"):
            mine.pan_action_finish()
        self.assertEqual(mine.stage_id.name, "Gepland")

    def test_the_planners_form_is_dutch(self):
        Order = self.env["fsm.order"].with_context(lang="nl_NL")
        view = self.env.ref("fieldservice.fsm_order_form")
        for kind in ("form", "list", "kanban", "search", "calendar"):
            arch = Order.get_view(view.id if kind == "form" else False, kind)["arch"]
            for text in re.findall(r'(?:string|placeholder|title)="([^"]*)"', arch):
                self.assertNotRegex(text, ENGLISH, kind)
        labels = Order.fields_get(["location_id", "person_id", "pan_customer_id"])
        self.assertEqual(labels["person_id"]["string"], "Monteur")
        self.assertEqual(labels["pan_customer_id"]["string"], "Klant")

    def test_what_oca_says_is_dutch_too(self):
        order = self.finished().with_context(lang="nl_NL")
        other = self.order(person=self.tech).with_context(lang="nl_NL")
        with self.assertRaisesRegex(UserError, "niet door te slepen"):
            other.stage_id = self.env.ref("fieldservice.fsm_stage_completed")
        with self.assertRaisesRegex(ValidationError, "Je kunt deze werkbon niet"):
            other.unlink()
        self.assertEqual(order.stage_id.name, "Voltooid")
        wizard = self.env["fsm.order.sign.wizard"].with_context(
            active_id=other.id, lang="nl_NL"
        )
        wizard.create({"signed_by": "Jan Smit", "signature": PNG}).action_sign()
        self.assertIn("Werkbon getekend door Jan Smit", other.message_ids[0].body)

    def test_our_stages_speak_dutch_after_installing(self):
        """They are made after the Dutch came in."""
        names = ("fsm_stage_scheduled", "fsm_stage_in_progress")
        stages = self.env["fsm.stage"]
        for name in names:
            stages |= self.env.ref(f"pan_field_service.{name}")
        self.env.cr.execute(
            "UPDATE fsm_stage SET name = name - 'nl_NL' WHERE id IN %s",
            [tuple(stages.ids)],
        )
        self.env.invalidate_all()
        speak_own_language(self.env)
        dutch = stages.with_context(lang="nl_NL")
        self.assertEqual(dutch.mapped("name"), ["Gepland", "Loopt"])

    def test_a_name_somebody_gave_stays(self):
        scheduled = self.env.ref("pan_field_service.fsm_stage_scheduled")
        done = self.env.ref("fieldservice.fsm_stage_completed")
        self.env.cr.execute("UPDATE fsm_stage SET name = name - 'nl_NL'")
        self.env.invalidate_all()
        scheduled.with_context(lang="en_US").name = "Date is set"
        own_texts.keep(self.env)
        speak_dutch(self.env)
        self.assertEqual(scheduled.with_context(lang="nl_NL").name, "Date is set")
        self.assertEqual(done.with_context(lang="nl_NL").name, "Voltooid")
