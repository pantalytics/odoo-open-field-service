# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .common import FieldServiceCase


@tagged("post_install", "-at_install")
class TestMap(FieldServiceCase):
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
        place = {"partner_latitude": 52.37, "partner_longitude": 4.88}
        cls.location.partner_id.write({**place, "pan_geo_state": "found"})

    def load(self, user, domain=()):
        Order = self.env["fsm.order"].with_user(user)
        return Order.pan_map_load(list(domain), ["display_name", "pan_address"])

    def test_by_time_with_place_and_workers(self):
        late = self.order(person=self.tech, start="2026-12-10 12:00:00")
        early = self.order(person=self.tech, start="2026-12-10 08:00:00")
        early.person_ids = self.other
        loose = self.order(start=False)
        data = self.load(self.planner, [("id", "in", (late | early | loose).ids)])
        self.assertEqual(
            [r["id"] for r in data["records"]], [early.id, late.id, loose.id]
        )
        first = data["records"][0]
        self.assertEqual(
            first["pan_workers"],
            [[self.tech.id, "Tess Technician"], [self.other.id, "Otto Other"]],
        )
        self.assertAlmostEqual(first["pan_place"]["lat"], 52.37)
        self.assertTrue(first["pan_place"]["move"])
        self.assertIn("Keizersgracht", first["pan_place"]["to"])

    def test_cancelled_is_not_done(self):
        cancelled = self.order(person=self.tech)
        cancelled.action_cancel()
        done = self.order(person=self.tech)
        done.action_complete()
        open_order = self.order(person=self.tech)
        self.assertTrue(cancelled.pan_is_cancelled)
        self.assertFalse(done.pan_is_cancelled or open_order.pan_is_cancelled)
        self.assertTrue(done.is_closed)

    def test_a_technician_has_their_own_work_only(self):
        mine = self.order(person=self.tech)
        other = self.order(person=self.other)
        both = mine | other
        data = self.load(self.tech_user, [("id", "in", both.ids)])
        self.assertEqual([r["id"] for r in data["records"]], mine.ids)
        self.assertFalse(data["records"][0]["pan_place"]["move"])
        Order = self.env["fsm.order"].with_user(self.tech_user)
        self.assertEqual(list(Order.pan_map_places(both.ids)), mine.ids)
        self.location.write({"partner_latitude": 0, "partner_longitude": 0})
        Order.pan_map_look_up(other.ids)
        self.assertFalse(self.location.pan_geo_state, "not of somebody else's work")
        with self.assertRaises(AccessError):
            self.as_tech(mine).pan_map_move(self.location.id, 52, 5)
        with self.assertRaises(AccessError):
            self.as_tech(other).pan_map_move(self.location.id, 52, 5)

    def test_who_has_no_field_service(self):
        """Also where OCA's fieldservice_project lets everybody read the orders."""
        user = new_test_user(self.env, login="nobody", groups="base.group_user")
        order = self.order(person=self.tech)
        self.location.partner_id.pan_geo_state = "hand"
        orders = self.env["fsm.order"].with_user(user)
        with self.assertRaises(AccessError):
            orders.pan_map_load([], ["display_name"])
        with self.assertRaises(AccessError):
            orders.pan_map_places(order.ids)
        with self.assertRaises(AccessError):
            orders.pan_map_look_up(order.ids)
        with self.assertRaises(AccessError):
            orders.browse(order.id).pan_map_move(self.location.id, 52, 5)

    def test_another_company(self):
        order = self.order(person=self.tech)
        company = self.env["res.company"].create({"name": "Second"})
        user = new_test_user(
            self.env,
            login="second",
            groups="fieldservice.group_fsm_manager",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )
        self.assertFalse(self.load(user, [("id", "=", order.id)])["records"])
        with self.assertRaises(AccessError):
            order.with_user(user).pan_map_move(self.location.id, 52, 5)

    def test_move_a_pin(self):
        order = self.order(person=self.tech)
        mine = order.with_user(self.planner)
        place = mine.pan_map_move(self.location.id, 51.123456, 5.654321)
        self.assertAlmostEqual(place["lat"], 51.123456)
        self.assertEqual(place["to"], "51.123456,5.654321")
        self.assertEqual(self.location.pan_geo_state, "hand")
        for wrong in ((0, 0), (91, 5), (50, 181), (float("nan"), 5)):
            with self.subTest(wrong), self.assertRaises(ValidationError):
                mine.pan_map_move(self.location.id, *wrong)
        # An old screen: the order went to another location.
        other = self.location.copy({"partner_id": False, "name": "Elsewhere"})
        order.location_id = other
        with self.assertRaises(UserError):
            mine.pan_map_move(self.location.id, 52, 5)

    def test_not_more_than_it_can_show(self):
        self.order(person=self.tech), self.order(person=self.tech)
        Order = self.env["fsm.order"].with_user(self.tech_user)
        data = Order.pan_map_load([], ["name"], limit=1)
        self.assertEqual((len(data["records"]), data["count"]), (1, 2))

    def test_many_orders_take_few_queries(self):
        orders = self.env["fsm.order"]
        for number in range(12):
            location = self.location.copy(
                {"partner_id": False, "name": f"Place {number}"}
            )
            orders |= self.order(person=self.tech, location_id=location.id)
        counts = []
        for some in (orders[:2], orders):
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            self.load(self.planner, [("id", "in", some.ids)])
            counts.append(self.env.cr.sql_log_count - before)
        self.assertLessEqual(counts[1], counts[0] + 3)

    def test_where_the_map_is(self):
        for name in ("action_fsm_dash_order", "action_fsm_operation_order"):
            action = self.env.ref(f"fieldservice.{name}")
            modes = [mode for _view, mode in action.views]
            self.assertEqual(modes.count("pan_map"), 1)
            self.assertNotEqual(modes[0], "pan_map")
        for name in ("action_my_work_today", "action_my_work"):
            action = self.env.ref(f"pan_field_service.{name}_window")
            modes = [mode for _view, mode in action.views]
            # pan_field_service_timeline puts its own view after these.
            self.assertEqual(modes[:3], ["kanban", "form", "pan_map"])
        Window = self.env["ir.actions.act_window"]
        Window._pan_add_map()
        self.assertEqual(action.view_mode.count("pan_map"), 0)
        Window._pan_take_map_away()
        self.assertFalse(Window.search([("view_mode", "like", "pan_map")]))

    def test_the_views_load(self):
        Order = self.env["fsm.order"]
        office = Order.with_user(self.planner).get_views([(False, "pan_map")])
        self.assertIn('route="person"', office["views"]["pan_map"]["arch"])
        mine = self.env.ref("pan_field_service.fsm_order_map_mine")
        views = Order.with_user(self.tech_user).get_views([(mine.id, "pan_map")])
        self.assertIn('route="day"', views["views"]["pan_map"]["arch"])
        for model, arch in (
            ("res.partner", "<pan_map/>"),
            ("fsm.order", '<pan_map route="week"/>'),
            ("fsm.order", "<pan_map><button/></pan_map>"),
            ("fsm.order", '<pan_map><field name="nothing"/></pan_map>'),
        ):
            with self.subTest(arch), self.assertRaises(ValidationError):
                self.env["ir.ui.view"].create({"model": model, "arch": arch})
