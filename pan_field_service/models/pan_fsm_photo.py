# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PanFsmPhoto(models.Model):
    """A photo a technician takes on site, shown as a gallery on the order.

    The image is stored as an attachment (``image.mixin``), so the gallery
    reads small thumbnails and the report the full picture.
    """

    _name = "pan.fsm.photo"
    _description = "Work order photo"
    _inherit = ["image.mixin"]
    _order = "sequence, id"

    order_id = fields.Many2one(
        "fsm.order", required=True, index=True, ondelete="cascade"
    )
    name = fields.Char(string="Caption")
    sequence = fields.Integer(default=10)
