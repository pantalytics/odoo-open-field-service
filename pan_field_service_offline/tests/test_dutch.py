# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

MODULE = "pan_field_service_offline"


@tagged("post_install", "-at_install")
class TestDutch(TransactionCase):
    def test_every_string_has_dutch(self):
        """A new label or button without Dutch stops here. Add it to i18n/nl.po."""
        dutch = {
            entry.msgid: entry.msgstr
            for entry in polib.pofile(file_path(f"{MODULE}/i18n/nl.po"))
            if entry.msgstr and not entry.obsolete and not entry.fuzzy
        }
        rows = TranslationModuleReader(self.env.cr, modules=[MODULE])
        self.assertFalse({row[4] for row in rows} - set(dutch))
        for english, text in dutch.items():
            wanted = sorted(re.findall(r"%(?:\(\w+\))?s", english))
            self.assertEqual(sorted(re.findall(r"%(?:\(\w+\))?s", text)), wanted)
