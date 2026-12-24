# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api
from odoo.addons.pan_field_service import own_texts


def migrate(cr, version):
    """There is Dutch now. It comes in after this, where there is none."""
    own_texts.keep(api.Environment(cr, SUPERUSER_ID, {}))
