# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError
from odoo.tests import Form, new_test_user

from .common import FieldServiceCase


class TestBookkeeper(FieldServiceCase):
    """Who invoices does so without a right in Field Service."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.load_a_chart()
        cls.env.ref("pan_field_service.product_field_service_hour").list_price = 80
        cls.pump = cls.env["product.product"].create({"name": "Pump", "list_price": 50})
        cls.open_order = cls.env["fsm.order"].create({"location_id": cls.location.id})
        cls.done = cls.env["fsm.order"].create(
            {"location_id": cls.location.id, "resolution": "<p>Cleaned</p>"}
        )
        cls.done.pan_duration = 2
        for order in cls.open_order | cls.done:
            cls.env["pan.fsm.material"].create(
                {"order_id": order.id, "product_id": cls.pump.id}
            )
        cls.done.action_complete()

    def user(self, groups):
        return new_test_user(self.env, login=f"user{groups}", groups=groups)

    def test_a_bookkeeper_invoices(self):
        user = self.user("account.group_account_invoice")
        self.env.flush_all()
        self.env.invalidate_all()
        action = self.env.ref("pan_field_service.action_work_orders_invoice")
        menu = self.env.ref("pan_field_service.menu_work_orders_invoice")
        self.assertIn(menu.id, menu.with_user(user)._visible_menu_ids())
        Order = self.env["fsm.order"].with_user(user)
        views = Order.get_views(action.views, {"toolbar": True})["views"]
        self.assertFalse(views["form"]["toolbar"].get("print"))
        # A status bar reads every stage, which is no business of theirs.
        self.assertNotIn("stage_id", views["form"]["arch"])
        found = Order.search(
            [("pan_to_invoice", "=", True), ("pan_customer_id", "ilike", "Ada")]
        )
        self.assertEqual(found, self.done)
        form = Form(found, view="pan_field_service.fsm_order_form_invoice")
        self.assertEqual(form.pan_customer_id, self.customer)
        self.assertEqual(len(form.pan_material_ids), 1)
        result = found.pan_action_create_invoice()
        if result["res_model"] == "pan.fsm.no.tax":
            question = self.env["pan.fsm.no.tax"].with_user(user)
            result = question.browse(result["res_id"]).action_without_tax()
        invoice = self.env["account.move"].with_user(user).browse(result["res_id"])
        self.assertEqual(invoice.partner_id, self.customer)
        self.assertEqual(sorted(invoice.invoice_line_ids.mapped("quantity")), [1, 2])
        invoice.action_post()
        self.assertFalse(found.pan_to_invoice)
        self.assertEqual(found.action_view_invoices()["res_id"], invoice.id)

    def test_a_bookkeeper_reads_done_orders_only(self):
        user = self.user("account.group_account_invoice")
        self.env.flush_all()
        self.env.invalidate_all()
        Order = self.env["fsm.order"].with_user(user)
        Material = self.env["pan.fsm.material"].with_user(user)
        self.assertEqual(Order.search([]), self.done)
        self.assertEqual(Material.search([]).order_id, self.done)
        with self.assertRaises(AccessError):
            self.open_order.with_user(user).read(["name"])
        with self.assertRaises(AccessError):
            self.open_order.with_user(user).pan_action_create_invoice()
        for vals in (
            {"pan_title": "x"},
            {"pan_duration": 9},
            {"invoice_lines": [(5,)]},
        ):
            with self.assertRaises(AccessError):
                self.done.with_user(user).write(vals)
        for operation in ("write", "create", "unlink"):
            self.assertFalse(Order.has_access(operation))
            self.assertFalse(Material.has_access(operation))
        for model in ("pan.fsm.photo", "pan.fsm.clock", "fsm.location", "fsm.person"):
            self.assertFalse(self.env[model].with_user(user).has_access("read"), model)

    def test_who_gets_nothing_more(self):
        menu = self.env.ref("pan_field_service.menu_work_orders_invoice")
        # OCA's fieldservice_project lets every employee read orders: not ours.
        self.env["ir.model.access"].search(
            [
                ("model_id.model", "=", "fsm.order"),
                ("group_id", "=", self.env.ref("base.group_user").id),
            ]
        ).active = False
        for groups in ("base.group_user", "account.group_account_readonly"):
            user = self.user(groups)
            self.assertFalse(self.done.with_user(user).has_access("read"), groups)
            self.assertNotIn(menu.id, menu.with_user(user)._visible_menu_ids())
        technician = self.done.with_user(self.tech_user)
        with self.assertRaises(AccessError):
            technician.pan_action_create_invoice()
        # Plans and corrects, and does not invoice.
        planner = self.user("fieldservice.group_fsm_dispatcher")
        with self.assertRaises(AccessError):
            self.done.with_user(planner).pan_action_create_invoice()
        self.assertFalse(self.done.invoice_ids)
