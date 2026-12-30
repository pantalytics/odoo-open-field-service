# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, RedirectWarning, UserError
from odoo.tests import Form, new_test_user

from .common import PNG, FieldServiceCase


class TestInvoice(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "project_id" in cls.env["account.analytic.line"]._fields:
            cls.env["hr.employee"].create({"name": "Tess", "user_id": cls.tech_user.id})
        company = cls.env.company
        if not cls.env["account.journal"].search_count(
            [("type", "=", "sale"), ("company_id", "=", company.id)]
        ):
            # A database without a localization has no journals yet.
            cls.env["account.chart.template"].try_loading("generic_coa", company)
        cls.product = cls.env.ref("pan_field_service.product_field_service_hour")
        cls.product.list_price = 80.0

    def done_order(self):
        order = self.as_tech(self.order(person=self.tech))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        with self.at("2026-12-10 10:15:00"):
            order.pan_action_stop()
        order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        order.pan_action_finish()
        return order.with_user(self.env.user)

    def test_invoice_from_the_order(self):
        order = self.done_order()
        action = order.pan_action_create_invoice()
        invoice = order.invoice_ids
        self.assertEqual(len(invoice), 1)
        self.assertEqual(action["res_id"], invoice.id)
        self.assertEqual(invoice.move_type, "out_invoice")
        self.assertEqual(invoice.partner_id, self.customer)
        self.assertEqual(invoice.invoice_origin, order.name)
        line = invoice.invoice_line_ids
        self.assertEqual(line.product_id, self.product)
        self.assertAlmostEqual(line.quantity, 2.25)
        self.assertAlmostEqual(line.price_unit, 80.0)
        # fieldservice_account's link, both ways.
        self.assertEqual(order.invoice_count, 1)
        self.assertEqual(invoice.fsm_order_ids, order)

    def test_not_before_done_and_not_twice(self):
        open_order = self.order(person=self.tech)
        with self.assertRaisesRegex(UserError, "Finish"):
            open_order.pan_action_create_invoice()
        order = self.done_order()
        order.pan_action_create_invoice()
        with self.assertRaisesRegex(UserError, "already has an invoice"):
            order.pan_action_create_invoice()

    def test_goes_to_the_invoice_address(self):
        address = self.env["res.partner"].create(
            {"name": "Accounts", "type": "invoice", "parent_id": self.customer.id}
        )
        order = self.done_order()
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.partner_id, address)

    def test_no_price_asks_for_one(self):
        self.product.list_price = 0
        order = self.done_order()
        with self.assertRaisesRegex(RedirectWarning, "hourly rate"):
            order.pan_action_create_invoice()
        self.assertFalse(order.invoice_ids)

    def test_no_price_and_no_right_to_set_one(self):
        self.product.list_price = 0
        order = self.done_order()
        accountant = new_test_user(
            self.env,
            login="acc",
            groups="fieldservice.group_fsm_user,account.group_account_invoice",
        )
        with self.assertRaisesRegex(UserError, "Ask someone who may change products"):
            order.with_user(accountant).pan_action_create_invoice()
        self.product.list_price = 80
        order.with_user(accountant).pan_action_create_invoice()
        self.assertEqual(order.invoice_count, 1)

    def test_the_product_was_deleted(self):
        self.product.unlink()
        order = self.done_order()
        action = order.pan_action_create_invoice()
        self.assertEqual(action["res_model"], "product.product")
        self.env["product.product"].browse(action["res_id"]).list_price = 75
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.price_unit, 75)

    def test_a_user_sees_the_journal_items_of_orders_only(self):
        order = self.done_order()
        order.pan_action_create_invoice()
        mine = order.invoice_ids.invoice_line_ids
        account = self.env["account.account"].search([], limit=1)
        entry = self.env["account.move"].create(
            {
                "line_ids": [
                    (0, 0, {"name": "Salary", "debit": 10, "account_id": account.id}),
                    (0, 0, {"name": "Salary", "credit": 10, "account_id": account.id}),
                ]
            }
        )
        salary = entry.line_ids
        for groups, sees_all in (
            ("fieldservice.group_fsm_user", False),
            ("fieldservice.group_fsm_manager", False),
            ("fieldservice.group_fsm_user,account.group_account_invoice", True),
            ("fieldservice.group_fsm_user,account.group_account_readonly", True),
        ):
            with self.subTest(groups=groups):
                user = new_test_user(self.env, f"u{hash(groups)}", groups=groups)
                Line = self.env["account.move.line"].with_user(user)
                seen = Line.search([("id", "in", (mine | salary).ids)])
                self.assertEqual(seen, (mine | salary if sees_all else mine))
                if sees_all:
                    continue
                with self.assertRaises(AccessError):
                    salary.with_user(user).read(["name"])
                with self.assertRaises(AccessError):
                    salary[0].with_user(user).name = "Changed"
                # Nor by putting the line on an order.
                with self.assertRaises(AccessError):
                    order.with_user(user).invoice_lines = salary
        salary[0].with_user(user).check_access("read")

    def test_a_planner_opens_an_invoiced_order(self):
        """Without any right on invoices."""
        order = self.done_order()
        order.pan_action_create_invoice()
        planner = new_test_user(
            self.env, login="plan", groups="fieldservice.group_fsm_dispatcher"
        )
        with Form(order.with_user(planner)) as form:
            form.pan_title = "Boiler"
        self.assertEqual(order.pan_title, "Boiler")

    def test_again_after_a_cancelled_invoice(self):
        order = self.done_order()
        self.assertTrue(order.pan_to_invoice)
        order.pan_action_create_invoice()
        self.assertFalse(order.pan_to_invoice)
        order.invoice_ids.button_cancel()
        self.assertTrue(order.pan_to_invoice)
        order.pan_action_create_invoice()
        self.assertEqual(len(order.invoice_ids), 2)

    def test_nothing_to_invoice_without_time(self):
        order = self.order(person=self.tech)
        order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        order.pan_action_finish()
        self.assertFalse(order.pan_to_invoice)
        with self.assertRaisesRegex(UserError, "No time"):
            order.pan_action_create_invoice()
        order.pan_duration = 1.5  # filled in by the office
        self.assertTrue(order.pan_to_invoice)
