# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user
from odoo.tools import mute_logger
from odoo.tools.misc import file_path

from .common import PNG
from .test_material import MaterialCase

ODD_NAME = "🔧 שלום <b>bold</b> <script>alert(1)</script> " + "x" * 500


class TestEdges(MaterialCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.make_employees()

    def report(self, order):
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        return html.decode()

    def test_odd_names(self):
        self.pump.name = ODD_NAME
        self.customer.name = ODD_NAME
        order = self.order(person=self.tech, pan_title=ODD_NAME)
        self.used(order, self.pump, 1)
        order.write({"signature": PNG, "signed_by": ODD_NAME})
        order.with_user(self.tech_user).pan_action_finish()
        html = self.report(order)
        self.assertIn("שלום", html)
        self.assertNotIn("<script>alert(1)", html)

    def test_an_archived_product_stays_on_the_order(self):
        order = self.order(person=self.tech)
        material = self.used(order, self.hose, 1)
        self.hose.active = False
        self.assertIn("Hose", self.report(order))
        order.action_complete()
        self.assertEqual(order._pan_materials_to_invoice(), {material: 1})

    def test_no_or_less_material(self):
        order = self.order(person=self.tech)
        with (
            self.assertRaises(IntegrityError),
            mute_logger("odoo.sql_db"),
            self.env.cr.savepoint(),
        ):
            self.used(order, self.pump, -1)
        # Taken along and not used: not on the report, nothing to invoice.
        none = self.used(order, self.pump, 0)
        self.assertFalse(none._pan_to_invoice())
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        self.assertNotIn("o_pan_materials", html.decode())

    def test_nothing_for_the_portal(self):
        portal = new_test_user(
            self.env, login="of_customer", groups="base.group_portal"
        )
        portal.partner_id.parent_id = self.customer
        order = self.order(person=self.tech)
        material = self.used(order, self.pump, 1)
        order.with_user(self.tech_user).pan_action_start()
        photo = self.env["pan.fsm.photo"].create(
            {"order_id": order.id, "name": "x", "image_1920": PNG}
        )
        for record in (order, material, photo, order.pan_clock_ids):
            with self.subTest(model=record._name), self.assertRaises(AccessError):
                record.with_user(portal).read(["id", "create_date"])
        with self.assertRaises(AccessError):
            order.with_user(portal).pan_action_start()

    def test_a_clock_is_set_by_start_and_stop_only(self):
        order = self.order(person=self.tech).with_user(self.tech_user)
        order.pan_action_start()
        clock = order.pan_clock_ids
        with self.assertRaises(AccessError):
            clock.started_at = "2020-01-01 00:00:00"
        with self.assertRaises(AccessError):
            clock.unlink()
        with self.assertRaises(AccessError):
            clock.create({"order_id": order.id, "user_id": self.other_user.id})

    def test_another_company(self):
        there = self.env["res.company"].create({"name": "There"})
        planner = new_test_user(
            self.env, login="there", groups="fieldservice.group_fsm_dispatcher"
        )
        planner.write({"company_ids": [(6, 0, there.ids)], "company_id": there.id})
        order = self.order(person=self.tech, company_id=self.env.company.id)
        material = self.used(order, self.pump, 1)
        self.assertFalse(
            self.env["pan.fsm.material"].with_user(planner).search([]) & material
        )
        with self.assertRaises(AccessError):
            material.with_user(planner).read(["quantity"])

    def test_an_order_with_material_that_is_deleted(self):
        order = self.order(start=False)
        material = self.used(order, self.pump, 1)
        order.unlink()
        self.assertFalse(material.exists())

    def test_a_broken_photo(self):
        order = self.order(person=self.tech).with_user(self.tech_user)
        with self.assertRaises(UserError):
            self.env["pan.fsm.photo"].with_user(self.tech_user).create(
                {"order_id": order.id, "name": "x", "image_1920": "bm8gcGljdHVyZQ=="}
            )

    def test_the_update_keeps_a_running_clock(self):
        """Before 19.0.1.6.0 the clock was on the order."""
        order = self.order(person=self.tech)
        self.env.flush_all()
        self.env.cr.execute(
            """UPDATE fsm_order SET pan_timer_running = true, pan_started_by_id = %s,
               pan_started_at = '2026-12-10 08:00:00' WHERE id = %s""",
            [self.tech_user.id, order.id],
        )
        self.env.invalidate_all()
        path = "pan_field_service/migrations/19.0.1.6.0/post-migrate.py"
        space = {}
        with open(file_path(path)) as script:
            exec(compile(script.read(), path, "exec"), space)  # noqa: S102
        version = "19.0.1.5.1"
        space["migrate"](self.env.cr, version)
        with self.at("2026-12-10 10:00:00"):
            self.assertEqual(order.pan_clock_ids.user_id, self.tech_user)
            order._pan_stop_clocks()
        self.assertAlmostEqual(order.pan_duration, 2.0)
