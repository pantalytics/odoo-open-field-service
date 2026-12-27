# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import html_sanitize

LIMIT = 1000
LOOK_UP = 200  # addresses one opened map may ask for
TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'


class FSMOrder(models.Model):
    """What the map view of work orders reads and writes. Every method searches the
    orders with the rights of who asks; the places come with those."""

    _inherit = "fsm.order"

    @api.model
    @api.readonly
    def pan_map_load(self, domain, field_names, limit=LIMIT):
        """The orders by planned time, with where they are and who is on them."""
        limit = min(limit or LIMIT, LIMIT)
        domain = Domain(domain)
        orders = self.search(domain, limit=limit + 1, order="scheduled_date_start, id")
        count = len(orders)
        if count > limit:
            orders, count = orders[:limit], self.search_count(domain)
        records, places = orders.read(field_names), orders._pan_map_places()
        for order, record in zip(orders, records):
            workers = (order.person_id | order.person_ids).sudo()
            record["pan_place"] = places[order.id]
            record["pan_workers"] = [[w.id, w.name] for w in workers]
        return {
            "records": records,
            "count": count,
            "tiles": self._pan_map_tiles(),
            "look_up": self.env["res.partner"]._pan_geo_when() != "off",
        }

    @api.model
    def _pan_map_tiles(self):
        """Where the browser gets the background, or False."""
        get = self.env["ir.config_parameter"].sudo().get_param
        kind = get("pan_field_service.map_tiles") or "osm"
        if kind == "osm":
            return {"url": TILES, "credit": CREDIT}
        url = kind == "own" and get("pan_field_service.map_tile_url")
        credit = get("pan_field_service.map_tile_credit") or ""
        return bool(url) and {"url": url, "credit": str(html_sanitize(credit))}

    def _pan_map_places(self):
        """``{order id: ...}``: the coordinates, or why there are none."""
        # OCA's fieldservice_project lets everybody read orders, and not where they are.
        self.env["fsm.location"].check_access("read")
        locations = self.location_id
        mine = locations._filtered_access("write")
        places = {}
        for order in self:
            location = order.location_id
            partner = location.sudo().partner_id
            here = partner._pan_has_place()
            state = "found" if here else partner.pan_geo_state
            if not here and state not in ("wanted", "not_found"):
                state = "new" if partner._pan_full_address() else "incomplete"
            to = partner._pan_place_by_hand() or order.pan_address
            if not to and here:
                to = f"{partner.partner_latitude:.6f},{partner.partner_longitude:.6f}"
            places[order.id] = {
                "location": location.id,
                "lat": partner.partner_latitude,
                "lng": partner.partner_longitude,
                "state": state,
                "to": to or False,
                "move": location in mine,
            }
        return places

    @api.model
    def pan_map_places(self, order_ids):
        """Where these are by now, of those that are still there."""
        return self.search([("id", "in", order_ids)])._pan_map_places()

    @api.model
    def pan_map_look_up(self, order_ids):
        """Somebody has these on a map: look up where they are, the days around now
        first. Not for work that is done."""
        self.env["fsm.location"].check_access("read")
        orders = self.search(
            Domain("id", "in", order_ids) & Domain("is_closed", "=", False)
        )
        now = fields.Datetime.now()
        orders = orders.sorted(
            lambda o: (
                abs(o.scheduled_date_start - now)
                if o.scheduled_date_start
                else timedelta.max
            )
        )
        partners = orders.sudo().location_id.partner_id.filtered(
            lambda p: not p.pan_geo_state and not p._pan_has_place()
        )
        partners[:LOOK_UP]._pan_geo_want()
        return self.pan_map_places(order_ids)

    def pan_map_move(self, location_id, latitude, longitude):
        """The place of the work, set by who may change the location."""
        self.ensure_one()
        self.check_access("read")
        location = self.location_id
        location.check_access("write")
        if location.id != location_id:
            raise UserError(
                self.env._("The order is at another location now. Load the map again.")
            )
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or not (
            latitude or longitude
        ):
            raise ValidationError(self.env._("This is not a place on the map."))
        location.sudo().partner_id.write(
            {
                "partner_latitude": latitude,
                "partner_longitude": longitude,
                "pan_geo_state": "hand",
            }
        )
        return self._pan_map_places()[self.id]
