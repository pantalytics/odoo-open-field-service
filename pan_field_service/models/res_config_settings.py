# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.exceptions import ValidationError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pan_geo_when = fields.Selection(
        [
            ("map", "When somebody opens the map"),
            ("all", "With every work order"),
            ("off", "Never"),
        ],
        string="Look up addresses",
        config_parameter="pan_field_service.geo_when",
        default="map",
    )
    pan_map_tiles = fields.Selection(
        [
            ("osm", "OpenStreetMap"),
            ("own", "Another server"),
            ("none", "None"),
        ],
        string="Map background",
        config_parameter="pan_field_service.map_tiles",
        default="osm",
    )
    pan_map_tile_url = fields.Char(
        string="Address of the server",
        config_parameter="pan_field_service.map_tile_url",
    )
    pan_map_tile_credit = fields.Char(
        string="Credit on the map",
        config_parameter="pan_field_service.map_tile_credit",
    )

    def set_values(self):
        url = self.pan_map_tile_url or ""
        if self.pan_map_tiles == "own" and not (
            url.startswith(("https://", "http://", "/"))
            and all(part in url for part in ("{z}", "{x}", "{y}"))
        ):
            raise ValidationError(
                self.env._(
                    "The address of a map server has {z}, {x} and {y} in it, like https://tiles.example.com/{z}/{x}/{y}.png"
                )
            )
        return super().set_values()
