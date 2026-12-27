# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Where an address is. Odoo's base_geolocalize has the coordinates and asks a service
for them; here is when it is asked, one address at a time and in the background."""

import logging
import time
from urllib.parse import quote_plus

from odoo import api, fields, models
from odoo.exceptions import UserError

from .fsm_order import MAPS_URL
from .jobs import setup_job

_logger = logging.getLogger(__name__)

ADDRESS = ("street", "zip", "city", "state_id", "country_id")
PLACE = ("partner_latitude", "partner_longitude")
WHEN = "pan_field_service.geo_when"
SERVER = "pan_field_service.geocoder_url"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
AGENT = "OpenFieldService/19.0 (https://github.com/pantalytics/odoo-open-field-service)"
STREET_RANK = 26  # Nominatim's place_rank of a street; a lower one is a town or a zip
PAUSE = 1.0  # seconds: what openstreetmap.org allows is one address a second
BATCH = 100
CRON = "pan_field_service.cron_geo_look_up"


class ResPartner(models.Model):
    _inherit = "res.partner"

    # Empty: never asked, and coordinates that are there come from somewhere else.
    pan_geo_state = fields.Selection(
        [
            ("wanted", "To look up"),
            ("found", "Found"),
            ("not_found", "Not found"),
            ("hand", "Set by hand"),
        ],
        string="Place on the map",
        readonly=True,
        index="btree_not_null",
    )

    def write(self, vals):
        address = {name: vals[name] for name in ADDRESS if name in vals}
        places = any(name in vals for name in PLACE)
        if places and "pan_geo_state" not in vals:
            vals = dict(vals, pan_geo_state=self._pan_geo_origin(vals))
        if not address or places:
            return super().write(vals)
        # Odoo throws the coordinates away with every address that is written, also with
        # the same one: an import that runs again would lose each pin set by hand.
        same = self.filtered(
            lambda p: p._pan_has_place() and not p._pan_other_address(address)
        )
        if same:
            rest = {name: vals[name] for name in vals if name not in address}
            super(ResPartner, same).write(rest)
        moved = self - same
        if not moved:
            return True
        other = moved.filtered(lambda p: p._pan_other_address(address))
        res = super(ResPartner, moved).write(dict(vals))
        other._pan_geo_address_changed()
        return res

    def _update_address(self, vals):
        """An address that comes along from the company goes past ``write``, and Odoo
        keeps the coordinates of the old one."""
        address = {name: vals[name] for name in ADDRESS if name in vals}
        other = self.filtered(lambda p: p._pan_other_address(address))
        res = super()._update_address(vals)
        placed = other.filtered(lambda p: p._pan_has_place())
        if placed:
            super(ResPartner, placed).write(dict.fromkeys(PLACE, 0.0))
        other._pan_geo_address_changed()
        return res

    def _pan_geo_origin(self, vals):
        """Whose place it is. The screen of a location writes the two one by one."""
        rest = [partner[name] for partner in self for name in PLACE if name not in vals]
        if not any([*rest, *(vals.get(name) for name in PLACE)]):
            return False
        return "found" if vals.get("date_localization") else "hand"

    def _pan_other_address(self, vals):
        self.ensure_one()
        for name, value in vals.items():
            now = self._fields[name].convert_to_write(self[name], self)
            if (now or False) != (value or False):
                return True
        return False

    def _pan_has_place(self):
        return bool(self.partner_latitude or self.partner_longitude)

    def _pan_place_by_hand(self):
        """As a maps site wants it, or False."""
        if self.pan_geo_state != "hand" or not self._pan_has_place():
            return False
        return f"{self.partner_latitude:.6f},{self.partner_longitude:.6f}"

    def _pan_full_address(self):
        """A town alone gives the middle of the town, where nobody has to be."""
        return bool(self.street and (self.zip or self.city))

    @api.model
    def _pan_geo_when(self):
        """When an address goes to the service: "map", for a map somebody opens, "all",
        with every work order, or "off"."""
        return self.env["ir.config_parameter"].sudo().get_param(WHEN) or "map"

    def _pan_geo_address_changed(self):
        """What the service had once is asked again; another address waits for a map."""
        again = self.filtered(
            lambda p: p.pan_geo_state in ("wanted", "found", "not_found")
        )
        changed = self.filtered("pan_geo_state").sudo()
        if changed:
            super(ResPartner, changed).write({"pan_geo_state": False})
        if self.env.context.get("import_file"):
            return
        if self._pan_geo_when() == "all":
            again |= (
                self.sudo()
                .filtered("fsm_location")
                .filtered(
                    lambda p: (
                        self.env["fsm.order"]
                        .sudo()
                        .search_count(
                            [
                                ("location_id.partner_id", "=", p.id),
                                ("is_closed", "=", False),
                            ],
                            limit=1,
                        )
                    )
                )
            )
        again._pan_geo_want()

    def _pan_geo_want(self):
        """Have these looked up. Not one that has a place, was looked for already or has
        no full address. Never called with contacts the client chose."""
        if self._pan_geo_when() == "off":
            return
        todo = self.sudo().filtered(
            lambda p: (
                not p.pan_geo_state and not p._pan_has_place() and p._pan_full_address()
            )
        )
        if not todo:
            return
        todo.write({"pan_geo_state": "wanted"})
        cron = self.env.ref(CRON, raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    @api.model
    def _pan_setup_geo_job(self):
        """Runs at once when a map asks for an address; each hour for what failed."""
        setup_job(
            self.env,
            CRON,
            {
                "name": "Field Service: look up addresses",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "code": "model._pan_geo_look_up()",
                "interval_type": "hours",
            },
        )

    def _pan_geo_address(self):
        partner = self.with_context(lang="en_US")
        return self.env["base.geocoder"].geo_query_address(
            street=partner.street,
            zip=partner.zip,
            city=partner.city,
            state=partner.state_id.name,
            country=partner.country_id.name,
        )

    @api.model
    def _pan_geo_look_up(self):
        """The scheduled action. No transaction is open while the service thinks, and
        what somebody changed meanwhile is left alone."""
        if self._pan_geo_when() == "off":
            return
        Partner = self.with_context(active_test=False)
        domain = [("pan_geo_state", "=", "wanted")]
        wanted = Partner.search(domain, order="id", limit=BATCH)
        cron = self.env["ir.cron"]
        cron._commit_progress(remaining=Partner.search_count(domain))
        known, trouble = {}, 0
        for partner in wanted:
            partner = partner.exists()
            address = partner and partner._pan_geo_address()
            country = partner.with_context(lang="en_US").country_id.name
            if cron._commit_progress(0 if address else 1) <= 0:
                break  # the turn of this job is over; what is left gets another
            if address and address not in known:
                try:
                    known[address] = self._pan_geo_ask(address, country)
                except UserError as error:
                    _logger.warning("Looking up an address failed: %s", error)
                    trouble += 1
                    if trouble == 3:
                        break
                finally:
                    self._pan_geo_pause()
            if address in known:
                partner._pan_geo_save(address, known[address])
                cron._commit_progress(1)
        if trouble:
            # Not these addresses but the service: again in an hour, not at once.
            cron._commit_progress(remaining=0)

    @api.model
    def _pan_geo_pause(self):
        time.sleep(PAUSE)

    @api.model
    def _pan_geo_ask(self, address, country):
        """(latitude, longitude), or None when there is no such address."""
        geocoder = self.env["base.geocoder"].with_context(pan_geo=True)
        return geocoder.geo_find(address, force_country=country)

    def _pan_geo_save(self, address, place):
        self.invalidate_recordset()
        partner = self.try_lock_for_update(allow_referencing=True)
        if (
            not partner
            or partner.pan_geo_state != "wanted"
            or partner._pan_has_place()
            or partner._pan_geo_address() != address
        ):
            return
        vals = {"pan_geo_state": "not_found"}
        if place:
            vals = {
                "partner_latitude": place[0],
                "partner_longitude": place[1],
                "date_localization": fields.Date.context_today(self),
                "pan_geo_state": "found",
            }
        partner.write(vals)


class BaseGeocoder(models.AbstractModel):
    _inherit = "base.geocoder"

    @api.model
    def _call_openstreetmap(self, addr, **kw):
        """For the background: says who asks, does not wait forever, can go to a server
        of your own, and knows a service that fails from an address that is not there."""
        if not self.env.context.get("pan_geo"):
            return super()._call_openstreetmap(addr, **kw)
        import requests

        url = self.env["ir.config_parameter"].sudo().get_param(SERVER) or NOMINATIM
        params = {"format": "jsonv2", "limit": 1, "q": addr}
        try:
            answer = requests.get(
                url, params=params, headers={"User-Agent": AGENT}, timeout=10
            )
            answer.raise_for_status()
            found = answer.json()
            if not found:
                return None
            if int(found[0].get("place_rank") or STREET_RANK) < STREET_RANK:
                return None
            return float(found[0]["lat"]), float(found[0]["lon"])
        except (requests.RequestException, ValueError, TypeError, LookupError) as error:
            # Without the error itself: it repeats the address.
            self._raise_query_error(type(error).__name__)


class FSMLocation(models.Model):
    _inherit = "fsm.location"

    def write(self, vals):
        """A place written together with an address is the place of that address."""
        res = super().write(vals)
        if any(name in vals for name in ADDRESS) and all(n in vals for n in PLACE):
            place = {name: vals[name] for name in PLACE}
            for location in self:
                if any(location[name] != place[name] for name in PLACE):
                    location.write(place)
        return res


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._pan_geo_new_place()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if "location_id" in vals or "pan_customer_id" in vals:
            self._pan_geo_new_place()
        return res

    def _pan_geo_new_place(self):
        """Only when every address is to be looked up. Not for an import."""
        if self.env.su or self.env.context.get("import_file"):
            return
        partners = self.env["res.partner"]
        if partners._pan_geo_when() == "all":
            open_orders = self.sudo().filtered(lambda o: not o.is_closed)
            open_orders.location_id.partner_id._pan_geo_want()

    @api.depends("location_id.pan_geo_state", *(f"location_id.{n}" for n in PLACE))
    def _compute_pan_address(self):
        """A pin that somebody set says more than the address."""
        super()._compute_pan_address()
        for order in self:
            if place := order.location_id.sudo().partner_id._pan_place_by_hand():
                order.pan_maps_url = MAPS_URL + quote_plus(place)

    @api.depends("location_id.pan_geo_state")
    def _compute_pan_plan_warning(self):
        super()._compute_pan_plan_warning()
        for order in self.filtered(lambda o: not o.is_closed):
            if order.location_id.pan_geo_state == "not_found":
                line = self.env._(
                    "The address of %s was not found on the map.",
                    order.location_id.display_name,
                )
                lines = [order.pan_plan_warning, line]
                order.pan_plan_warning = "\n".join(filter(None, lines))
