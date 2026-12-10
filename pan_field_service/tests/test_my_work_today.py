# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from .common import FieldServiceCase


class TestMyWorkToday(FieldServiceCase):
    def visible_today(self, user):
        action = self.env["fsm.order"].with_user(user).pan_action_my_work_today()
        self.assertEqual(action["res_model"], "fsm.order")
        return self.env["fsm.order"].with_user(user).search(action["domain"])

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

    def test_order_still_running_from_yesterday_stays(self):
        order = self.order(person=self.tech, start="2026-12-09 15:00:00")
        with self.at("2026-12-09 15:00:00"):
            self.as_tech(order).pan_action_start()
        with self.at("2026-12-10 07:00:00"):
            self.assertIn(order, self.visible_today(self.tech_user))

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

    def test_menu_visible_to_technician(self):
        menus = self.env["ir.ui.menu"].with_user(self.tech_user)._visible_menu_ids()
        self.assertIn(self.env.ref("pan_field_service.menu_my_work_today").id, menus)
