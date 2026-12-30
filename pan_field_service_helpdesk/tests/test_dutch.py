# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

MODULE = "pan_field_service_helpdesk"


@tagged("post_install", "-at_install")
class TestDutch(TransactionCase):
    def test_every_string_of_the_bridge_has_dutch(self):
        """A new label or button without Dutch stops here. Add it to i18n/nl.po."""
        dutch = {
            entry.msgid
            for entry in polib.pofile(file_path(f"{MODULE}/i18n/nl.po"))
            if entry.msgstr and not entry.obsolete and not entry.fuzzy
        }
        rows = TranslationModuleReader(self.env.cr, modules=[MODULE])
        self.assertFalse({row[4] for row in rows} - dutch)

    def test_the_ticket_is_dutch(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        module = self.env["ir.module.module"].search([("name", "=", MODULE)])
        module._update_translations(["nl_NL"])
        self.env.invalidate_all()
        Ticket = self.env["helpdesk.ticket"].with_context(lang="nl_NL")
        shown = re.findall(r'string="([^"]*)"', Ticket.get_view(False, "form")["arch"])
        self.assertIn("Werkbon maken", shown)
        self.assertIn("Werkbonnen", shown)
