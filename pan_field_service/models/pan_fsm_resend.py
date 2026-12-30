# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from uuid import uuid4

from odoo import api, fields, models


class PanFsmResend(models.AbstractModel):
    """A line somebody adds on a phone, known by a key from before it is saved."""

    _name = "pan.fsm.resend"
    _description = "Line that can be sent twice"

    pan_key = fields.Char(string="Key", copy=False)

    @api.model
    def default_get(self, fields):
        values = super().default_get(fields)
        if "pan_key" in fields:
            values["pan_key"] = str(uuid4())
        return values
