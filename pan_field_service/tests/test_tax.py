# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_field_service import post_init_hook
from odoo.exceptions import RedirectWarning
from odoo.tests import new_test_user
from odoo.tools import file_path

from .common import PNG, FieldServiceCase


class TestTax(FieldServiceCase):
    """No hour and no material goes on an invoice without sales tax unnoticed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.make_employees()
        cls.company = cls.env.company
        # Demo data has companies with a tax of their own; here is one.
        others = cls.env["res.company"].search([]) - cls.company
        others.account_sale_tax_id = False
        if not cls.company.account_sale_tax_id:
            cls.env["account.chart.template"].try_loading("generic_coa", cls.company)
        cls.tax = cls.company.account_sale_tax_id
        cls.product = cls.env.ref("pan_field_service.product_field_service_hour")
        cls.product.write({"list_price": 80, "taxes_id": [(6, 0, cls.tax.ids)]})
        cls.valve = cls.env["product.product"].create(
            {"name": "Valve", "list_price": 120, "taxes_id": [(6, 0, cls.tax.ids)]}
        )

    def done_order(self, material=False, **values):
        order = self.as_tech(self.order(person=self.tech, **values))
        with self.at("2026-12-10 08:00:00"):
            order.pan_action_start()
        if material:
            order.pan_material_ids = [(0, 0, {"product_id": self.valve.id})]
        with self.at("2026-12-10 10:00:00"):
            order.write({"signature": PNG, "signed_by": "Ada Lovelace"})
            order.pan_action_finish()
        return order.with_user(self.env.user)

    def asked(self, order):
        action = order.pan_action_create_invoice()
        self.assertFalse(order.invoice_ids)
        self.assertEqual(action["res_model"], "pan.fsm.no.tax")
        return self.env[action["res_model"]].browse(action["res_id"])

    def test_a_chart_that_comes_later(self):
        self.product.taxes_id = False
        self.company.account_sale_tax_id = False
        order = self.done_order()
        # No default sales tax: nobody is asked for one.
        order.pan_action_create_invoice()
        self.assertFalse(order.invoice_ids.invoice_line_ids.tax_ids)
        self.env["account.chart.template"].try_loading("generic_coa", self.company)
        self.assertEqual(self.product.taxes_id, self.company.account_sale_tax_id)
        self.assertTrue(self.product.taxes_id)
        order = self.done_order()
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.amount_total, 2 * 80 * 1.15)

    def test_each_company_its_own(self):
        self.product.taxes_id = False
        other = self.env["res.company"].create({"name": "Company B"})
        self.env["account.chart.template"].try_loading("generic_coa", other)
        self.assertEqual(self.product.sudo().taxes_id, other.account_sale_tax_id)
        # Company A has one for long: what is missing there is no accident.
        self.assertTrue(self.asked(self.done_order()))

    def test_at_install(self):
        self.product.taxes_id = False
        post_init_hook(self.env)
        self.assertEqual(self.product.taxes_id, self.tax)

    def test_another_tax_stays(self):
        low = self.tax.copy({"name": "Low", "amount": 9})
        self.product.taxes_id = low
        self.company.account_sale_tax_id = False
        self.company.account_sale_tax_id = self.tax
        self.assertEqual(self.product.taxes_id, low)

    def test_taken_off_and_the_default_changes(self):
        self.product.taxes_id = False
        self.company.account_sale_tax_id = self.tax.copy({"name": "New"})
        self.assertFalse(self.product.taxes_id)

    def test_asked_and_set(self):
        self.product.taxes_id = False
        order = self.done_order()
        wizard = self.asked(order)
        self.assertEqual(wizard.product_ids, self.product)
        self.assertTrue(wizard.can_set)
        self.assertEqual(wizard.action_set_tax()["res_id"], self.product.id)
        self.product.taxes_id = self.tax
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.tax_ids, self.tax)

    def test_asked_and_meant(self):
        self.valve.taxes_id = False
        order = self.done_order(material=True)
        wizard = self.asked(order)
        self.assertEqual(wizard.product_ids, self.valve)
        action = wizard.action_without_tax()
        invoice = order.invoice_ids
        self.assertEqual(action["res_id"], invoice.id)
        lines = invoice.invoice_line_ids
        self.assertEqual(
            lines.filtered(lambda li: li.product_id == self.product).tax_ids, self.tax
        )
        self.assertFalse(lines.filtered(lambda li: li.product_id == self.valve).tax_ids)

    def test_asked_who_may_not_change_products(self):
        self.product.taxes_id = False
        user = new_test_user(
            self.env,
            "acc",
            groups="fieldservice.group_fsm_user,account.group_account_invoice",
        )
        order = self.done_order().with_user(user)
        wizard = self.asked(order).with_user(user)
        self.assertFalse(wizard.can_set)
        wizard.action_without_tax()
        self.assertEqual(order.invoice_count, 1)

    def test_the_price_comes_first(self):
        self.product.write({"taxes_id": False, "list_price": 0})
        with self.assertRaises(RedirectWarning):
            self.done_order().pan_action_create_invoice()

    def test_the_tax_of_the_account_will_do(self):
        self.product.taxes_id = False
        income = self.product._get_product_accounts()["income"]
        income.tax_ids = self.tax
        order = self.done_order()
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.tax_ids, self.tax)

    def test_made_again_after_it_was_deleted(self):
        self.product.unlink()
        action = self.done_order().pan_action_create_invoice()
        product = self.env["product.product"].browse(action["res_id"])
        self.assertEqual(product.taxes_id, self.tax)

    def abroad(self):
        """Customers in Germany pay a tax of nothing."""
        position = self.env["account.fiscal.position"].create(
            {
                "name": "Reverse charge",
                "auto_apply": True,
                "country_id": self.env.ref("base.de").id,
            }
        )
        reverse = self.tax.copy(
            {
                "name": "Reverse",
                "amount": 0,
                "fiscal_position_ids": [(6, 0, position.ids)],
                "original_tax_ids": [(6, 0, self.tax.ids)],
            }
        )
        self.customer.country_id = self.env.ref("base.de")
        return position, reverse

    def test_a_customer_abroad(self):
        position, reverse = self.abroad()
        self.location.country_id = self.env.ref("base.de")
        order = self.done_order(material=True)
        order.pan_action_create_invoice()
        self.assertEqual(order.invoice_ids.fiscal_position_id, position)
        self.assertEqual(order.invoice_ids.invoice_line_ids.tax_ids, reverse)

    def test_work_at_home_for_a_customer_abroad(self):
        self.abroad()
        home = self.company.account_fiscal_country_id
        self.location.country_id = home
        order = self.done_order(material=True)
        order.pan_action_create_invoice()
        invoice = order.invoice_ids
        self.assertEqual(invoice.partner_id, self.customer)
        self.assertEqual(invoice.partner_shipping_id, self.location.partner_id)
        self.assertEqual(invoice.invoice_line_ids.tax_ids, self.tax)

    # The update

    def migrate(self):
        path = file_path("pan_field_service/migrations/19.0.1.6.3/end-migrate.py")
        space = {"__name__": "end-migrate"}
        with open(path) as script:
            exec(compile(script.read(), path, "exec"), space)  # noqa: S102
        self.env.flush_all()
        with self.assertLogs("end-migrate", "INFO") as logs:
            space["_logger"].info("start")
            space["migrate"](self.env.cr, "19.0.1.6.2")
        self.env.invalidate_all()
        return "\n".join(logs.output)

    def made(self, product, when):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE product_product SET create_date = %s WHERE id = %s",
            [when, product.id],
        )
        self.env.invalidate_all()

    def test_the_update_repairs_and_tells(self):
        posted, draft, right = (self.done_order() for _i in range(3))
        self.product.taxes_id = False
        for order in posted | draft:
            self.asked(order).action_without_tax()
        posted.invoice_ids.action_post()
        self.product.taxes_id = self.tax
        right.pan_action_create_invoice()
        self.product.taxes_id = False
        self.made(self.product, "2000-01-01")
        log = self.migrate()
        self.assertEqual(self.product.taxes_id, self.tax)
        note = self.company.partner_id.message_ids[:1].body
        for order in posted | draft:
            invoice = order.invoice_ids
            self.assertFalse(invoice.invoice_line_ids.tax_ids)
            self.assertIn(f"id {invoice.id}, {invoice.state}", log)
            self.assertIn(f'data-oe-id="{invoice.id}"', note)
        self.assertNotIn(f"id {right.invoice_ids.id},", log)

    def test_the_update_leaves_what_was_set_by_hand(self):
        order = self.done_order()
        self.product.taxes_id = False
        self.asked(order).action_without_tax()
        self.made(self.product, "2100-01-01")
        notes = self.company.partner_id.message_ids
        self.assertIn("somebody took it off", self.migrate())
        self.assertFalse(self.product.taxes_id)
        self.assertEqual(self.company.partner_id.message_ids, notes)
        low = self.tax.copy({"name": "Low", "amount": 9})
        self.product.taxes_id = low
        self.made(self.product, "2000-01-01")
        self.migrate()
        self.assertEqual(self.product.taxes_id, low)
