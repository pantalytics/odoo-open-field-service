# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

import polib

from odoo.addons.pan_field_service.tests.test_dutch import placeholders, speak_dutch
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

from .common import WorksheetCase

MODULE = "pan_field_service_worksheet"


@tagged("post_install", "-at_install")
class TestDutch(WorksheetCase):
    def test_every_string_has_dutch(self):
        """A new label or button without Dutch stops here. Add it to i18n/nl.po."""
        entries = polib.pofile(file_path(f"{MODULE}/i18n/nl.po"))
        dutch = {
            entry.msgid
            for entry in entries
            if entry.msgstr and not entry.obsolete and not entry.fuzzy
        }
        rows = TranslationModuleReader(self.env.cr, modules=[MODULE])
        self.assertFalse({row[4] for row in rows} - dutch)
        for entry in entries:
            self.assertEqual(placeholders(entry.msgid), placeholders(entry.msgstr))

    def test_the_technician_reads_dutch(self):
        speak_dutch(self.env)
        module = self.env.ref("base.module_pan_field_service_worksheet")
        module._update_translations(["nl_NL"])
        self.env.invalidate_all()
        order = self.order(person=self.tech)
        self.worksheet(order)
        mine = self.as_tech(order).with_context(lang="nl_NL")
        view = self.env.ref("pan_field_service.fsm_order_form_mobile")
        shown = re.findall(r'string="([^"]*)"', mine.get_view(view.id, "form")["arch"])
        self.assertIn("Werkbladen", shown)
        self.assertIn("Werkblad toevoegen", shown)
        with self.refused_with(UserError, "Beantwoord eerst deze vragen"):
            mine.pan_action_sign()
