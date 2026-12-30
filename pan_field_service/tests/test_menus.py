# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import new_test_user, tagged
from odoo.tools import file_path

from .common import FieldServiceCase

OCA = "fieldservice.group_fsm_"


@tagged("post_install", "-at_install")
class TestMenus(FieldServiceCase):
    """One icon, Field Service: a technician comes to their own work, the office to
    its overview."""

    def menus(self, user):
        return self.env["ir.ui.menu"].with_user(user).load_web_menus(False)

    def opens(self, menus):
        """What Field Service opens. No other app of the home screen is ours."""
        apps = [menus[app] for app in menus["root"]["children"]]
        ours = [a["xmlid"] for a in apps if "field_service" in a["xmlid"]]
        self.assertFalse(ours)
        root = [a for a in apps if a["xmlid"] == "fieldservice.root"]
        self.assertEqual(len(root), 1)
        return root[0]["actionID"]

    def test_a_technician_comes_to_their_own_work(self):
        menus = self.menus(self.tech_user)
        self.assertEqual(
            self.opens(menus),
            self.env.ref("pan_field_service.action_my_work_today_window").id,
        )
        root = self.env.ref("fieldservice.root").id
        inside = {
            menu["xmlid"]
            for menu in menus.values()
            if menu["appID"] == root and menu["id"] != root
        }
        self.assertEqual(
            inside,
            {
                "fieldservice.operations",
                "pan_field_service.menu_fsm_my_work_today",
                "pan_field_service.menu_my_work",
            },
        )

    def test_the_office_comes_to_its_overview(self):
        today = self.env.ref("pan_field_service.menu_fsm_my_work_today").id
        overview = self.env.ref("fieldservice.action_fsm_dash_order").id
        technician = "pan_field_service.group_technician"
        for groups in (
            OCA + "dispatcher",
            OCA + "manager",
            f"{OCA}dispatcher,{technician}",
        ):
            with self.subTest(groups):
                user = new_test_user(self.env, login=groups, groups=groups)
                menus = self.menus(user)
                self.assertEqual(self.opens(menus), overview)
                self.assertIn(today, menus)
                self.assertIn(self.env.ref("fieldservice.data").id, menus)

    def test_a_menu_of_another_module_is_not_the_technicians(self):
        orders = self.env.ref("fieldservice.action_fsm_operation_order")
        menu = self.env["ir.ui.menu"].create(
            {
                "name": "Late",
                "parent_id": self.env.ref("fieldservice.operations").id,
                "sequence": 1,
                "action": f"{orders._name},{orders.id}",
            }
        )
        self.env["ir.ui.menu"]._pan_open_to_technicians()
        self.assertNotIn(menu.id, self.menus(self.tech_user))
        user = new_test_user(self.env, login="own", groups=OCA + "user_own")
        self.assertIn(menu.id, self.menus(user))

    def test_the_old_app_goes(self):
        """A database that has My Work, with a menu somebody added to it."""
        Menu = self.env["ir.ui.menu"]
        root = Menu.create({"name": "My Work"})
        today = Menu.create({"name": "My work today", "parent_id": root.id})
        orders = self.env.ref("fieldservice.action_fsm_operation_order")
        added = Menu.create(
            {
                "name": "Late",
                "parent_id": root.id,
                "action": f"{orders._name},{orders.id}",
            }
        )
        self.env["ir.model.data"]._update_xmlids(
            [
                {"xml_id": "pan_field_service.menu_my_work_root", "record": root},
                {"xml_id": "pan_field_service.menu_my_work_today", "record": today},
            ]
        )
        path = file_path("pan_field_service/migrations/19.0.1.8.0/post-migrate.py")
        space = {}
        with open(path) as script:
            exec(compile(script.read(), path, "exec"), space)  # noqa: S102
        for _again in range(2):
            space["migrate"](self.env.cr, "19.0.1.6.3")
            self.env.invalidate_all()
            self.assertFalse((root | today).exists())
            self.assertEqual(added.parent_id, self.env.ref("fieldservice.operations"))
            Menu._pan_open_to_technicians()
            self.assertIn(added.id, self.menus(self.tech_user))
