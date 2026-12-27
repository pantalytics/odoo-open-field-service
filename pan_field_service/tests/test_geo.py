# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

import requests

from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .common import FieldServiceCase

GEO = "odoo.addons.pan_field_service.models.res_partner_geo"
CANAL = (52.3759, 4.8897)


class GeoCase(FieldServiceCase):
    """With the service for addresses replaced: ``self.asked`` is what it got."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = new_test_user(
            cls.env,
            login="planner",
            name="Pia Planner",
            groups="fieldservice.group_fsm_dispatcher",
            tz="Europe/Amsterdam",
        )
        cls.partner = cls.location.partner_id

    def setUp(self):
        super().setUp()
        self.asked = []
        self.known = {"Keizersgracht 1, 1015 CJ Amsterdam, Netherlands": CANAL}
        Partner = type(self.env["res.partner"])
        Cron = type(self.env["ir.cron"])
        for target, name, new in (
            (Partner, "_pan_geo_ask", self.ask),
            (Partner, "_pan_geo_pause", lambda model: self.asked.append("pause")),
            (Cron, "_commit_progress", self.progress),
        ):
            patcher = patch.object(target, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def progress(self, processed=0, *, remaining=None, deactivate=False):
        self.env.flush_all()
        self.remaining = remaining if remaining is not None else self.remaining
        return 1000

    def ask(self, address, country):
        self.asked.append(address)
        found = self.known.get(address)
        if isinstance(found, Exception):
            raise found
        return found

    @property
    def addresses(self):
        return [address for address in self.asked if address != "pause"]

    def when(self, value):
        self.env["ir.config_parameter"].set_param("pan_field_service.geo_when", value)

    def look_up(self):
        self.asked.clear()
        self.env["res.partner"]._pan_geo_look_up()
        self.env.invalidate_all()
        return self.addresses

    def open_map(self, user, orders):
        Order = self.env["fsm.order"].with_user(user)
        return Order.pan_map_look_up(orders.ids)


@tagged("post_install", "-at_install")
class TestGeo(GeoCase):
    def test_nothing_goes_out_before_somebody_opens_a_map(self):
        order = self.order(person=self.tech)
        self.assertFalse(self.partner.pan_geo_state)
        self.assertFalse(self.look_up())
        places = self.open_map(self.tech_user, order)
        self.assertEqual(places[order.id]["state"], "wanted")
        self.assertFalse(self.addresses, "a map does not wait for the service")
        self.assertEqual(self.look_up(), list(self.known))
        self.assertEqual(self.asked[-1], "pause", "not two in one second")
        self.assertEqual(self.partner.pan_geo_state, "found")
        self.assertAlmostEqual(self.location.partner_latitude, CANAL[0], 4)
        self.assertTrue(self.partner.date_localization)
        self.open_map(self.tech_user, order)
        self.assertFalse(self.look_up())

    def test_never(self):
        self.when("off")
        order = self.order(person=self.tech)
        places = self.open_map(self.tech_user, order)
        self.assertEqual(places[order.id]["state"], "new")
        self.partner.pan_geo_state = "wanted"  # from before it was switched off
        self.assertFalse(self.look_up())

    def test_with_every_work_order(self):
        self.when("all")
        self.order(person=self.tech)
        self.assertFalse(self.partner.pan_geo_state, "not for an import")
        Order = self.env["fsm.order"].with_user(self.planner)
        Order.create({"location_id": self.location.id})
        self.assertEqual(self.partner.pan_geo_state, "wanted")

    def test_an_address_that_comes_later(self):
        self.when("all")
        self.partner.write({"street": False})
        order = self.env["fsm.order"].with_user(self.planner)
        order = order.create({"location_id": self.location.id})
        self.assertFalse(self.partner.pan_geo_state)
        self.assertEqual(order._pan_map_places()[order.id]["state"], "incomplete")
        self.location.with_user(self.planner).sudo().street = "Keizersgracht 1"
        self.assertEqual(self.partner.pan_geo_state, "wanted")

    def test_not_found_is_said_and_not_asked_again(self):
        self.known.clear()
        order = self.order(person=self.tech)
        self.open_map(self.tech_user, order)
        self.assertEqual(len(self.look_up()), 1)
        self.assertEqual(self.partner.pan_geo_state, "not_found")
        self.assertIn("was not found on the map", order.pan_plan_warning)
        found = self.env["fsm.order"].with_user(self.planner)
        found = found.search([("location_id.pan_geo_state", "=", "not_found")])
        self.assertEqual(found, order)
        for _again in range(2):
            self.open_map(self.tech_user, order)
            self.assertFalse(self.look_up())
        # Written again as it was, as an import does.
        self.location.write({"street": "Keizersgracht 1"})
        self.assertFalse(self.look_up())
        # Repaired: asked once more, without a map.
        self.location.write({"street": "Prinsengracht 2"})
        self.known["Prinsengracht 2, 1015 CJ Amsterdam, Netherlands"] = (52.37, 4.88)
        self.assertEqual(len(self.look_up()), 1)
        self.assertEqual(self.partner.pan_geo_state, "found")
        self.assertFalse(order.pan_plan_warning)

    def test_what_somebody_typed_stays(self):
        self.location.write({"partner_latitude": 51.5, "partner_longitude": 5.5})
        self.assertEqual(self.partner.pan_geo_state, "hand")
        order = self.order(person=self.tech)
        self.open_map(self.tech_user, order)
        self.assertFalse(self.look_up())
        # The same address again leaves the pin, for one contact and in a batch.
        self.partner.write({"street": "Keizersgracht 1", "city": "Amsterdam"})
        both = self.partner | self.customer
        both.write({"zip": "1015 CJ", "comment": "x"})
        self.assertEqual(self.customer.zip, "1015 CJ")
        self.assertAlmostEqual(self.location.partner_latitude, 51.5)
        self.assertEqual(self.partner.pan_geo_state, "hand")
        self.assertIn("51.5", order.pan_maps_url)
        # Another address: that pin is not there.
        self.partner.street = "Prinsengracht 2"
        self.assertFalse(self.partner.partner_latitude)
        self.assertFalse(self.partner.pan_geo_state)
        self.assertIn("Prinsengracht", order.pan_maps_url)

    def test_coordinates_that_were_there_stay(self):
        """Of before this module, or imported: no state, a place."""
        self.partner.write({"partner_latitude": 51.5, "partner_longitude": 5.5})
        self.partner.pan_geo_state = False
        order = self.order(person=self.tech)
        places = self.open_map(self.tech_user, order)
        self.assertEqual(places[order.id]["state"], "found")
        self.assertFalse(self.look_up())

    def test_an_address_and_its_place_in_one_go(self):
        self.location.write(
            {
                "partner_latitude": 51.5,
                "partner_longitude": 5.5,
                "street": "Prinsengracht 2",
            }
        )
        self.assertAlmostEqual(self.location.partner_latitude, 51.5)
        self.assertAlmostEqual(self.location.partner_longitude, 5.5)
        self.assertEqual(self.location.street, "Prinsengracht 2")

    def test_the_place_is_emptied(self):
        self.location.write({"partner_latitude": 51.5, "partner_longitude": 5.5})
        self.location.write({"partner_latitude": 0, "partner_longitude": 0})
        self.assertFalse(self.partner.pan_geo_state)
        self.open_map(self.tech_user, self.order(person=self.tech))
        self.assertEqual(len(self.look_up()), 1)

    def test_changed_while_the_service_was_thinking(self):
        order = self.order(person=self.tech)
        self.open_map(self.tech_user, order)
        original = self.ask

        def ask(_model, address, country):
            self.partner.write({"partner_latitude": 1, "partner_longitude": 2})
            return original(address, country)

        with patch.object(type(self.env["res.partner"]), "_pan_geo_ask", ask):
            self.look_up()
        self.assertEqual(self.partner.partner_latitude, 1)
        self.assertEqual(self.partner.pan_geo_state, "hand")

    def test_the_service_is_down(self):
        self.known = {address: UserError("down") for address in self.known}
        order = self.order(person=self.tech)
        self.open_map(self.tech_user, order)
        with self.assertLogs(GEO, "WARNING"):
            self.look_up()
        self.assertEqual(self.partner.pan_geo_state, "wanted", "it is asked later")
        self.assertEqual(self.remaining, 0, "not at once again")

    def test_one_address_of_two_locations_is_asked_once(self):
        twin = self.location.copy({"partner_id": False, "name": "Second floor"})
        twin.write({"street": "Keizersgracht 1", "zip": "1015 CJ"})
        twin.write({"city": "Amsterdam", "country_id": self.env.ref("base.nl").id})
        orders = self.order(person=self.tech)
        orders |= self.order(person=self.tech, location_id=twin.id)
        self.open_map(self.tech_user, orders)
        self.assertEqual(len(self.look_up()), 1)
        self.assertEqual(twin.pan_geo_state, "found")

    def test_the_job_mails_nobody_about_old_orders(self):
        """It is the only job of this module, and an update starts no look-up."""
        data = self.env["ir.model.data"].search(
            [("module", "=", "pan_field_service"), ("model", "=", "ir.cron")]
        )
        self.assertEqual(data.mapped("name"), ["cron_geo_look_up"])
        self.order(person=self.tech, start="2020-01-06 08:00:00")
        self.env.flush_all()
        before = self.env["mail.message"].search_count([])
        self.look_up()
        self.assertFalse(self.asked)
        self.assertEqual(self.env["mail.message"].search_count([]), before)

    def test_done_work_is_not_looked_up(self):
        order = self.order(person=self.tech)
        order.action_complete()
        self.open_map(self.tech_user, order)
        self.assertFalse(self.partner.pan_geo_state)

    def test_an_address_from_the_company_takes_the_old_place_away(self):
        contact = self.env["res.partner"].create(
            {"name": "Bob", "parent_id": self.customer.id, "type": "contact"}
        )
        self.customer.write({"street": "Prinsengracht 2", "city": "Amsterdam"})
        contact.write({"partner_latitude": 51.5, "partner_longitude": 5.5})
        self.customer.write({"street": "Keizersgracht 1"})
        self.assertEqual(contact.street, "Keizersgracht 1")
        self.assertFalse(contact.partner_latitude)


@tagged("post_install", "-at_install")
class TestGeoService(FieldServiceCase):
    """What goes over the line to Nominatim, and what its answers mean."""

    def ask(self, answer, status=200):
        response = requests.Response()
        response.status_code = status
        response._content = answer
        with patch.object(requests, "get", return_value=response) as get:
            place = self.env["res.partner"]._pan_geo_ask("Keizersgracht 1", "NL")
        return place, get

    def test_the_answers(self):
        place, get = self.ask(b'[{"lat": "52.1", "lon": "4.2", "place_rank": 30}]')
        self.assertEqual(place, (52.1, 4.2))
        args, options = get.call_args
        self.assertEqual(args, ("https://nominatim.openstreetmap.org/search",))
        self.assertEqual(options["params"]["q"], "Keizersgracht 1")
        self.assertIn("OpenFieldService", options["headers"]["User-Agent"])
        self.assertTrue(options["timeout"])
        self.assertIsNone(self.ask(b"[]")[0])
        town = b'[{"lat": "52.1", "lon": "4.2", "place_rank": 16}]'
        self.assertIsNone(self.ask(town)[0], "the middle of a town is no address")

    def test_trouble_is_not_an_address_that_is_not_there(self):
        for answer, status in ((b"[]", 429), (b"<html>", 200), (b'{"error": 1}', 200)):
            with self.subTest(answer), self.assertRaises(UserError):
                self.ask(answer, status)

    def test_a_server_of_your_own(self):
        self.env["ir.config_parameter"].set_param(
            "pan_field_service.geocoder_url", "https://geo.example.com/search"
        )
        _place, get = self.ask(b"[]")
        self.assertEqual(get.call_args[0], ("https://geo.example.com/search",))

    def test_settings(self):
        Settings = self.env["res.config.settings"]
        self.assertEqual(Settings.create({}).pan_geo_when, "map")
        with self.assertRaises(ValidationError):
            Settings.create({"pan_map_tiles": "own"}).execute()
        Order = self.env["fsm.order"]
        self.assertIn("openstreetmap.org", Order._pan_map_tiles()["url"])
        url = "https://tiles.example.com/{z}/{x}/{y}.png"
        credit = "<b>Me</b><script>alert(1)</script>"
        Settings.create(
            {
                "pan_map_tiles": "own",
                "pan_map_tile_url": url,
                "pan_map_tile_credit": credit,
            }
        ).execute()
        tiles = Order._pan_map_tiles()
        self.assertEqual(tiles["url"], url)
        self.assertNotIn("script", tiles["credit"])
        Settings.create({"pan_map_tiles": "none"}).execute()
        self.assertFalse(Order._pan_map_tiles())
