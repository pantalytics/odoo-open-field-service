# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user

from .common import PNG, FieldServiceCase

_logger = logging.getLogger(__name__)
CANCELLED = "fieldservice.fsm_stage_cancelled"


class MaterialCase(FieldServiceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stock = "stock.picking" in cls.env
        cls.pump, cls.hose = cls.env["product.product"].create(
            [
                {"name": "Pump", "type": "consu", "list_price": 120},
                {"name": "Hose", "type": "consu", "list_price": 8},
            ]
        )
        if cls.stock:
            cls.pump.is_storable = True

    def used(self, order, product, quantity):
        return self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": product.id, "quantity": quantity}
        )


class TestMaterial(MaterialCase):
    def test_on_the_report(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "pan_field_service.action_report_work_order", order.ids
        )
        self.assertIn("Pump", html.decode())

    def test_whose(self):
        mine, theirs = self.order(person=self.tech), self.order(person=self.other)
        Material = self.env["pan.fsm.material"].with_user(self.tech_user)
        made = Material.create({"order_id": mine.id, "product_id": self.pump.id})
        self.assertEqual(made.quantity, 1)
        with self.assertRaises(AccessError):
            Material.create({"order_id": theirs.id, "product_id": self.pump.id})
        hidden = self.used(theirs, self.pump, 1)
        self.assertNotIn(hidden, Material.search([]))

    def test_out_of_stock_when_done(self):
        _logger.info(
            "pan_field_service branch: stock %s", "on" if self.stock else "off"
        )
        order = self.order(person=self.tech)
        material = self.used(order, self.pump, 2)
        order.with_user(self.tech_user).write({"signature": PNG, "signed_by": "Ada"})
        order.with_user(self.tech_user).pan_action_finish()
        if not self.stock:
            return
        self.assertEqual(self.pump.qty_available, -2)
        picking = self.env["stock.picking"].search([("origin", "=", order.name)])
        self.assertEqual(picking.state, "done")
        self.assertEqual(picking.partner_id, self.location.partner_id)
        # Reopened and done again: only what came with it.
        order.stage_id = self.env.ref("pan_field_service.fsm_stage_in_progress")
        order.action_complete()
        self.assertEqual(self.pump.qty_available, -2)
        material.quantity = 3
        self.assertEqual(self.pump.qty_available, -3)
        # Two were in the van after all.
        material.quantity = 1
        self.assertEqual(self.pump.qty_available, -1)
        material.unlink()
        self.assertEqual(self.pump.qty_available, 0)

    def test_cancelled_takes_nothing(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_cancel()
        if self.stock:
            self.assertEqual(self.pump.qty_available, 0)

    def test_serial_numbers_wait_for_the_office(self):
        if not self.stock:
            return
        self.pump.tracking = "serial"
        order = self.order(person=self.tech)
        self.used(order, self.pump, 1)
        order.action_complete()
        picking = self.env["stock.picking"].search([("origin", "=", order.name)])
        self.assertNotIn(picking.state, ("done", "draft", "cancel"))
        self.assertIn(picking.name, order.message_ids[:1].body)


class TestMaterialInvoice(MaterialCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        if not cls.env["account.journal"].search_count(
            [("type", "=", "sale"), ("company_id", "=", company.id)]
        ):
            cls.env["account.chart.template"].try_loading("generic_coa", company)
        cls.hour = cls.env.ref("pan_field_service.product_field_service_hour")
        cls.hour.list_price = 80
        cls.office = new_test_user(
            cls.env,
            login="office",
            groups="fieldservice.group_fsm_dispatcher,account.group_account_invoice",
        )

    def bill(self, order):
        order.with_user(self.office).pan_action_create_invoice()
        return order.invoice_ids.sorted("id")[-1]

    def test_with_the_hours_and_once(self):
        order = self.order(person=self.tech)
        pump = self.used(order, self.pump, 2)
        order.pan_duration = 1.5
        order.action_complete()
        to_invoice = [("pan_to_invoice", "=", True)]
        self.assertIn(order, self.env["fsm.order"].search(to_invoice))
        invoice = self.bill(order)
        lines = {li.product_id: li.quantity for li in invoice.invoice_line_ids}
        self.assertEqual(lines, {self.hour: 1.5, self.pump: 2})
        self.assertEqual(invoice.amount_untaxed, 1.5 * 80 + 2 * 120)
        self.assertFalse(order.pan_to_invoice)
        self.assertNotIn(order, self.env["fsm.order"].search(to_invoice))
        with self.assertRaisesRegex(UserError, "already has an invoice"):
            order.with_user(self.office).pan_action_create_invoice()
        # One more, found in the van later, and an hour more.
        self.used(order, self.hose, 3)
        pump.quantity = 3
        order.pan_duration = 2.5
        rest = self.bill(order)
        lines = {li.product_id: li.quantity for li in rest.invoice_line_ids}
        self.assertEqual(lines, {self.hour: 1, self.pump: 1, self.hose: 3})

    def test_credited_it_comes_back(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_complete()
        invoice = self.bill(order)  # no hours: the rate is not asked
        invoice.action_post()
        self.assertFalse(order.pan_to_invoice)
        invoice._reverse_moves(cancel=True)
        order.invalidate_recordset()
        self.assertTrue(order.pan_to_invoice)
        again = self.bill(order)
        self.assertEqual(again.invoice_line_ids.quantity, 2)

    def test_a_draft_credit_note_changes_nothing(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_complete()
        invoice = self.bill(order)
        invoice.action_post()
        credit = invoice._reverse_moves()
        self.assertEqual(credit.state, "draft")
        order.invalidate_recordset()
        self.assertFalse(order.pan_to_invoice)
        credit.action_post()
        order.invalidate_recordset()
        self.assertTrue(order.pan_to_invoice)

    def test_only_material_on_the_invoice(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_complete()
        self.bill(order)
        with self.assertRaisesRegex(UserError, "already has an invoice"):
            order.with_user(self.office).pan_action_create_invoice()

    def test_invoiced_it_stays(self):
        order = self.order(person=self.tech)
        pump = self.used(order, self.pump, 2)
        hose = self.used(order, self.hose, 1)
        order.action_complete()
        invoice = self.bill(order)
        for change in (
            pump.unlink,
            order.action_cancel,
            lambda: pump.write({"quantity": 1}),
            lambda: pump.write({"product_id": self.hose.id}),
        ):
            with self.assertRaisesRegex(UserError, "Credit that first"):
                change()
        self.assertFalse(order.stage_id == self.env.ref(CANCELLED))
        pump.quantity = 3  # one more goes on the next invoice
        invoice.action_post()
        invoice._reverse_moves(cancel=True)
        pump.quantity = 0
        hose.unlink()
        order.action_cancel()

    def test_an_accountant_bills_a_signed_order(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.write({"signature": PNG, "signed_by": "Ada"})
        order.action_complete()
        self.office = new_test_user(
            self.env,
            login="accountant",
            groups="fieldservice.group_fsm_user,account.group_account_invoice",
        )
        self.assertEqual(self.bill(order).invoice_line_ids.quantity, 2)

    def test_deleted_invoice_line(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_complete()
        self.bill(order).unlink()
        order.invalidate_recordset()
        self.assertTrue(order.pan_to_invoice)

    def test_a_field_service_user_changes_no_invoice(self):
        order = self.order(person=self.tech)
        self.used(order, self.pump, 2)
        order.action_complete()
        line = self.bill(order).invoice_line_ids
        user = new_test_user(
            self.env, login="reader", groups="fieldservice.group_fsm_user"
        )
        self.assertEqual(line.with_user(user).quantity, 2)
        with self.assertRaises(AccessError):
            line.with_user(user).price_unit = 1
        with self.assertRaises(AccessError):
            line.with_user(user).unlink()
