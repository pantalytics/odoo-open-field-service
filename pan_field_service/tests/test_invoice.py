# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError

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

    def test_nothing_to_invoice_without_time(self):
        order = self.order(person=self.tech)
        order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
        order.pan_action_finish()
        with self.assertRaisesRegex(UserError, "No time"):
            order.pan_action_create_invoice()
