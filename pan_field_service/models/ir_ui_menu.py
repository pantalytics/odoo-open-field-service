# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _pan_field_service_icon(self):
        """Our icon in the menu, if the menu is still there."""
        menu = self.env.ref("fieldservice.root", raise_if_not_found=False)
        if menu and menu.web_icon == "fieldservice,static/description/icon.png":
            menu.web_icon = "pan_field_service,static/description/icon.png"
