# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models

from .images import PrintableImage


class PanFsmPhoto(models.Model):
    """A photo a technician takes on site, shown as a gallery on the order.

    The image is stored as an attachment (``image.mixin``), so the gallery
    reads small thumbnails and the report the full picture.
    """

    _name = "pan.fsm.photo"
    _description = "Work order photo"
    _inherit = ["image.mixin", "pan.fsm.resend"]
    _order = "sequence, id"

    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    name = fields.Char(string="Caption")
    image_1920 = PrintableImage()
    sequence = fields.Integer(default=10)
    # Sent again while the first is still being saved.
    _once = models.UniqueIndex("(order_id, pan_key)", "This is saved already.")

    @api.model_create_multi
    def create(self, vals_list):
        photos = super().create(vals_list)
        photos.order_id._pan_check_not_signed_off()
        for photo in photos:
            photo._pan_note_on(photo.order_id, "", photo._pan_text())
        return photos

    def write(self, vals):
        self.sudo().order_id.with_env(self.env)._pan_check_not_signed_off()
        before = [(photo, photo.order_id, photo._pan_text()) for photo in self]
        res = super().write(vals)
        self.check_access("write")
        # On the order it went to as well.
        self.sudo().order_id.with_env(self.env)._pan_check_not_signed_off()
        for photo, order, old in before:
            new = photo._pan_text()
            if order != photo.order_id:
                photo._pan_note_on(order, old, "")
                photo._pan_note_on(photo.order_id, "", new)
            elif "image_1920" in vals:
                photo._pan_note_on(order, old, self.env._("%s, another photo", new))
            else:
                photo._pan_note_on(order, old, new)
        return res

    def unlink(self):
        self.sudo().order_id.with_env(self.env)._pan_check_not_signed_off()
        for photo in self:
            photo._pan_note_on(photo.order_id, photo._pan_text(), "")
        return super().unlink()

    def _pan_text(self):
        return self.name or self.env._("without a caption")

    def _pan_note_on(self, order, old, new):
        order._pan_note_changes([(self.env._("Photo"), old, new)])
