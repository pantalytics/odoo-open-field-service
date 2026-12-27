# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from ast import literal_eval

from lxml import etree

from .common import FieldServiceCase


class TestMyWorkToday(FieldServiceCase):
    def visible_today(self, user):
        action = self.env["fsm.order"].with_user(user).pan_action_my_work_today()
        self.assertEqual(action["res_model"], "fsm.order")
        mine = self.env["fsm.order"].with_user(user)
        seen = mine.search(literal_eval(action["domain"]))
        every = mine.search([])
        self.assertEqual(every.filtered("pan_my_work_today"), seen)
        return seen

    def test_own_orders_of_today_only(self):
        # The technician is in Amsterdam (UTC+1 in December): their today
        # runs from 23:00 UTC the day before to 23:00 UTC.
        early = self.order(person=self.tech, start="2026-12-09 23:30:00")
        noon = self.order(person=self.tech, start="2026-12-10 11:00:00")
        tomorrow = self.order(person=self.tech, start="2026-12-10 23:30:00")
        yesterday = self.order(person=self.tech, start="2026-12-09 12:00:00")
        theirs = self.order(person=self.other, start="2026-12-10 11:00:00")
        helper = self.order(person=self.other, start="2026-12-10 13:00:00")
        helper.person_ids = self.tech
        with self.at("2026-12-10 09:00:00"):
            seen = self.visible_today(self.tech_user)
        self.assertEqual(seen, early | noon | helper)
        self.assertNotIn(tomorrow, seen)
        self.assertNotIn(yesterday, seen)
        self.assertNotIn(theirs, seen)
        with self.at("2026-12-10 09:00:00"):
            self.assertEqual(self.visible_today(self.other_user), theirs | helper)

    def test_work_without_a_time_comes_last(self):
        loose = self.order(person=self.tech, start=False)
        noon = self.order(person=self.tech, start="2026-12-10 11:00:00")
        self.order(person=self.other, start=False)
        self.order(person=self.tech, start=False).action_cancel()
        with self.at("2026-12-10 09:00:00"):
            Order = self.env["fsm.order"].with_user(self.tech_user)
            action = Order.pan_action_my_work_today()
        view = self.env.ref("pan_field_service.fsm_order_kanban_today")
        arch = etree.fromstring(Order.get_view(view.id, "kanban")["arch"])
        self.assertEqual(arch.get("js_class"), "pan_my_work")
        with self.at("2026-12-10 09:00:00"):
            seen = Order.search(
                literal_eval(action["domain"]), order=arch.get("default_order")
            )
        self.assertEqual(seen.ids, [noon.id, loose.id])

    def test_order_still_running_from_yesterday_stays(self):
        order = self.order(person=self.tech, start="2026-12-09 15:00:00")
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.env["hr.employee"].create(
                {"name": "Tess", "user_id": self.tech_user.id}
            )
        with self.at("2026-12-09 15:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 07:00:00"):
            self.assertIn(order, self.visible_today(self.tech_user))

    def test_started_and_not_finished_stays(self):
        order = self.order(person=self.tech, start="2026-12-09 15:00:00")
        if "project_id" in self.env["account.analytic.line"]._fields:
            self.env["hr.employee"].create(
                {"name": "Tess", "user_id": self.tech_user.id}
            )
        with self.at("2026-12-09 15:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-09 16:00:00"):
            self.as_tech(order).pan_action_stop()
        with self.at("2026-12-10 07:00:00"):
            self.assertIn(order, self.visible_today(self.tech_user))
        order.action_cancel()
        with self.at("2026-12-10 07:00:00"):
            self.assertNotIn(order, self.visible_today(self.tech_user))

    def test_all_my_work_is_every_open_order(self):
        late = self.order(person=self.tech, start="2026-12-01 09:00:00")
        unplanned = self.order(person=self.tech, start=False)
        ahead = self.order(person=self.tech, start="2026-12-24 09:00:00")
        self.order(person=self.other)
        self.order(person=self.tech).action_cancel()
        Order = self.env["fsm.order"].with_user(self.tech_user)
        seen = Order.search(literal_eval(Order.pan_action_my_work()["domain"]))
        self.assertEqual(seen, late | unplanned | ahead)
        self.assertEqual(Order.search([]).filtered("pan_my_work"), seen)

    def test_the_first_screen_asks_nothing(self):
        """Odoo asks "Are you sure you want to run" before a server action that a page
        starts with, so what a technician comes in on is a window action."""
        for name in ("menu_fsm_my_work_today", "menu_my_work"):
            action = self.env.ref(f"pan_field_service.{name}").action
            self.assertEqual(action._name, "ir.actions.act_window")

    def test_action_opens_the_phone_views(self):
        action = (
            self.env["fsm.order"].with_user(self.tech_user).pan_action_my_work_today()
        )
        views = dict((mode, view) for view, mode in action["views"])
        self.assertEqual(
            views["kanban"], self.env.ref("pan_field_service.fsm_order_kanban_today").id
        )
        self.assertEqual(
            views["form"], self.env.ref("pan_field_service.fsm_order_form_mobile").id
        )
