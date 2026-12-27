# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import FieldServiceCase

_logger = logging.getLogger(__name__)
ACTION = "pan_field_service.action_sale_order_open_work_order"


@tagged("post_install", "-at_install")
class TestQuotation(FieldServiceCase):
    """A quotation for extra work, with the Sales app."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sales = "sale.order" in cls.env
        groups = "fieldservice.group_fsm_dispatcher"
        if cls.sales:
            groups += ",sales_team.group_sale_salesman"
        cls.office = new_test_user(cls.env, login="office", groups=groups)

    def setUp(self):
        super().setUp()
        _logger.info(
            "pan_field_service branch: quotation %s", "on" if self.sales else "off"
        )
        self.work = self.order(person=self.tech, pan_title="Boiler")

    def with_sales(self):
        if not self.sales:
            self.skipTest("Sales is not installed")
        return self.work.with_user(self.office)

    def test_without_sales(self):
        order = self.work.with_user(self.office)
        self.assertEqual(order.pan_can_quote, self.sales)
        self.assertEqual(order.pan_quotation_count, 0)
        self.assertEqual(
            bool(self.env.ref(ACTION, raise_if_not_found=False)), self.sales
        )

    def test_a_quotation_for_extra_work(self):
        order = self.with_sales()
        action = order.pan_action_new_quotation()
        sale = self.env["sale.order"].browse(action["res_id"])
        self.assertEqual(sale.partner_id, self.customer)
        self.assertEqual(sale.partner_shipping_id, self.location.partner_id)
        self.assertEqual(sale.origin, order.name)
        self.assertEqual(sale.state, "draft")
        self.assertIn(order.name, sale.message_ids[:1].body)
        order.invalidate_recordset()
        self.assertEqual(order.pan_quotation_count, 1)
        self.assertEqual(order.pan_action_view_quotations()["res_id"], sale.id)
        # And back.
        back = (
            self.env.ref(ACTION)
            .with_user(self.office)
            .with_context(active_model="sale.order", active_id=sale.id)
            .run()
        )
        self.assertEqual(back["res_id"], order.id)
        other = sale.copy({"origin": False})
        back = self.env["fsm.order"].with_user(self.office).pan_open_of_sale(other)
        self.assertEqual(back["tag"], "display_notification")

    def test_pressed_twice(self):
        order = self.with_sales()
        first = order.pan_action_new_quotation()["res_id"]
        self.assertEqual(order.pan_action_new_quotation()["res_id"], first)
        sale = self.env["sale.order"].browse(first)
        product = self.env["product.product"].create({"name": "Valve"})
        sale.order_line = [(0, 0, {"product_id": product.id})]
        second = order.pan_action_new_quotation()["res_id"]
        self.assertNotEqual(second, first)
        order.invalidate_recordset()
        self.assertEqual(order.pan_quotation_count, 2)
        # One deleted, one confirmed: the one that is left.
        self.env["sale.order"].browse(second).unlink()
        sale.action_confirm()
        order.invalidate_recordset()
        self.assertEqual(order.pan_quotation_count, 1)

    def test_it_does_not_bill_this_work(self):
        """Create invoice still takes the hours of the visit."""
        order = self.with_sales()
        product = self.env["product.product"].create(
            {"name": "Extra", "type": "service"}
        )
        sale = self.env["sale.order"].browse(order.pan_action_new_quotation()["res_id"])
        sale.order_line = [(0, 0, {"product_id": product.id})]
        sale.action_confirm()
        self.work.pan_duration = 2
        self.work.action_complete()
        self.assertEqual(self.work._pan_hours_to_invoice(), 2)

    def test_who(self):
        self.with_sales()
        order = self.as_tech(self.work)
        self.assertFalse(order.pan_can_quote)
        with self.assertRaises(AccessError):
            order.pan_action_new_quotation()
        self.work.with_user(self.office).pan_action_new_quotation()
        with self.assertRaises(AccessError):
            order.read(["pan_quotation_ids"])

    def test_a_copy_has_its_own(self):
        self.with_sales().pan_action_new_quotation()
        self.assertEqual(self.work.copy().pan_quotation_count, 0)


@tagged("post_install", "-at_install")
class TestSold(FieldServiceCase):
    """OCA fieldservice_sale, from the quotation to both invoices."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sold = "sale_line_id" in cls.env["fsm.order"]._fields
        if not cls.sold:
            return
        cls.load_a_chart()
        cls.seller = new_test_user(
            cls.env,
            login="seller",
            groups="sales_team.group_sale_salesman,fieldservice.group_fsm_user",
        )
        tax = cls.env.company.account_sale_tax_id
        cls.yearly, cls.repair, cls.pump = cls.env["product.product"].create(
            [
                {
                    "name": "Yearly service",
                    "type": "service",
                    "list_price": 250,
                    "field_service_tracking": "line",
                    "taxes_id": tax.ids,
                },
                {
                    "name": "Repair",
                    "type": "service",
                    "list_price": 80,
                    "field_service_tracking": "sale",
                    "taxes_id": tax.ids,
                },
                {
                    "name": "Pump",
                    "type": "consu",
                    "list_price": 120,
                    "taxes_id": tax.ids,
                },
            ]
        )

    def setUp(self):
        super().setUp()
        if not self.sold:
            self.skipTest("fieldservice_sale is not installed")

    def sell(self, *lines):
        sale = (
            self.env["sale.order"]
            .with_user(self.seller)
            .create(
                {
                    "partner_id": self.customer.id,
                    "order_line": [(0, 0, line) for line in lines],
                }
            )
        )
        # OCA finds a location that is the customer, not one the customer owns.
        self.assertFalse(sale.fsm_location_id)
        sale.fsm_location_id = self.location
        sale.action_confirm()
        return sale.with_env(self.env)

    def test_the_delivery_date_moves_the_visit(self):
        """OCA does it as who changed the date: here a technician who sells as well."""
        sells = new_test_user(
            self.env,
            login="sells",
            groups="sales_team.group_sale_salesman_all_leads,pan_field_service.group_technician",
        )
        sale = self.sell({"product_id": self.yearly.id})
        order = sale.fsm_order_ids
        order.person_id = self.env["fsm.person"].create(
            {"name": "Sells", "partner_id": sells.partner_id.id}
        )
        sale.with_user(sells).commitment_date = "2026-12-20 08:00:00"
        self.assertEqual(str(order.scheduled_date_start), "2026-12-20 08:00:00")
        for vals in (
            {"scheduled_date_start": "2026-12-21 08:00:00"},
            {"scheduled_date_start": "2026-12-20 08:00:00", "person_id": self.other.id},
        ):
            with self.subTest(vals), self.assertRaises(AccessError):
                order.with_user(sells).write(vals)

    def test_sold_done_and_billed_once(self):
        sale = self.sell(
            {
                "product_id": self.yearly.id,
                "name": "Yearly service\nBoiler in the attic",
            }
        )
        order = sale.fsm_order_ids
        self.assertEqual(len(order), 1)
        self.assertEqual(order.location_id, self.location)
        self.assertEqual(order.pan_customer_id, self.customer)
        self.assertEqual(order.pan_title, "Yearly service")
        self.assertIn("Boiler in the attic", order.description)
        self.assertEqual(sale.order_line.qty_delivered, 0)
        # The visit, with a pump that was not sold.
        order.write({"person_id": self.tech.id, "pan_duration": 2})
        self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": self.pump.id}
        )
        order.action_complete()
        self.assertEqual(sale.order_line.qty_delivered, 1)
        # Here only the pump, before and after the sales order bills the work.
        order.pan_action_create_invoice()
        extra = order.invoice_ids
        self.assertEqual(extra.invoice_line_ids.product_id, self.pump)
        invoice = sale._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.product_id, self.yearly)
        self.assertEqual(invoice.amount_untaxed, 250)
        order.invalidate_recordset()
        self.assertFalse(order.pan_to_invoice)
        with self.assertRaises(UserError):
            order.pan_action_create_invoice()

    def test_the_sales_order_bills_first(self):
        sale = self.sell({"product_id": self.yearly.id})
        order = sale.fsm_order_ids
        self.env["pan.fsm.material"].create(
            {"order_id": order.id, "product_id": self.pump.id}
        )
        order.pan_duration = 1
        order.action_complete()
        sale._create_invoices()
        order.invalidate_recordset()
        self.assertTrue(order.pan_to_invoice)
        order.pan_action_create_invoice()
        lines = order.invoice_ids.invoice_line_ids
        self.assertEqual(sorted(lines.mapped("price_unit")), [120, 250])

    def test_one_order_for_the_whole_sale(self):
        sale = self.sell({"product_id": self.repair.id}, {"product_id": self.pump.id})
        order = sale.fsm_order_ids
        self.assertEqual(order.pan_title, "Repair")
        order.pan_duration = 1
        order.action_complete()
        order.invalidate_recordset()
        self.assertFalse(order.pan_to_invoice)

    def test_the_location_that_came_with_an_order(self):
        """Who had a work order before is found by OCA; who had none is not,
        and a seller without Field Service gets no further."""
        partner = self.env["res.partner"].create({"name": "New customer"})
        self.env["fsm.order"].create({"pan_customer_id": partner.id})
        sale = self.env["sale.order"].with_user(self.seller)
        sale = sale.create({"partner_id": partner.id})
        self.assertEqual(sale.fsm_location_id.owner_id, partner)

    def test_a_subject_of_their_own(self):
        sale = self.sell({"product_id": self.yearly.id})
        order = self.order(sale_line_id=sale.order_line.id, pan_title="Mine")
        self.assertEqual(order.pan_title, "Mine")
