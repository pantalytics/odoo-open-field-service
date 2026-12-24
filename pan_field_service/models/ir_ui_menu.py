# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import hashlib

from odoo import Command, api, models

OURS = "pan_field_service,static/description/icon.png"
THEIRS = "fieldservice,static/description/icon.png"
# The sha256 of every icon.png we shipped, the one of now last.
PICTURES = (
    "18f0ad25513ab377e6f4b8db95d804e7a14abedee1bf4be4fb70ba6737333d32",
    "ec69f786c3a4569bb238ec03facd051b908d1cbdc933b5a20e0c4fbab35bb8f8",
)


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _pan_field_service_icon(self):
        """Our icon in the menu, if the menu is still there. Odoo keeps a copy of the
        picture, so an older one of ours is replaced too. What somebody chose or
        uploaded stays."""
        menu = self.env.ref("fieldservice.root", raise_if_not_found=False)
        if menu and menu._pan_field_service_picture() in ("theirs", "old"):
            menu.web_icon = OURS

    def _pan_field_service_picture(self):
        """Whose picture the menu shows: "theirs", "old" or "ours", else False."""
        stored = base64.b64decode(self.web_icon_data or b"")
        if self.web_icon == THEIRS:
            icon = base64.b64decode(self._compute_web_icon_data(THEIRS) or b"")
            return stored in (b"", icon) and "theirs"
        if self.web_icon == OURS:
            picture = hashlib.sha256(stored).hexdigest()
            if picture in PICTURES:
                return "ours" if picture == PICTURES[-1] else "old"
        return False

    @api.model
    def _pan_open_to_technicians(self):
        """A technician has the Field Service menu with only their own work in it, so
        that is what it opens on. The rest is for who has a right of OCA, as it was."""
        root = self.env.ref("fieldservice.root", raise_if_not_found=False) or self
        operations = self.env.ref("fieldservice.operations", raise_if_not_found=False)
        operations = operations or self
        technician = self.env.ref("pan_field_service.group_technician")
        for menu in (root | operations).filtered("group_ids"):
            menu.group_ids = [Command.link(technician.id)]
        rest = self.with_context(active_test=False).search(
            [
                ("parent_id", "in", (root | operations).ids),
                ("id", "not in", operations.ids),
                ("group_ids", "=", False),
            ]
        )
        rest.group_ids = self.env.ref("fieldservice.group_fsm_user_own")
