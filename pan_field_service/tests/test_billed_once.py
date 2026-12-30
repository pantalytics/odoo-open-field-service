# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import random
from datetime import datetime, timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import FieldServiceCase


class BillingCase(FieldServiceCase):
    """An order with hours on it, a project without a sales order and, with
    sale_timesheet, a sales order for hours."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        lines = cls.env["account.analytic.line"]
        cls.timesheets = "project_id" in lines._fields
        cls.sales = {"so_line", "is_so_line_edited"} <= set(lines._fields)
        if cls.timesheets:
            cls.env["hr.employee"].create(
                [
                    {"name": "Tess", "user_id": cls.tech_user.id},
                    {"name": "Otto", "user_id": cls.other_user.id},
                ]
            )
        company = cls.env.company
        if not cls.env["account.journal"].search_count(
            [("type", "=", "sale"), ("company_id", "=", company.id)]
        ):
            cls.env["account.chart.template"].try_loading("generic_coa", company)
        cls.env.ref("pan_field_service.product_field_service_hour").list_price = 80
        cls.clock = datetime(2026, 12, 10, 8)
        if not cls.sales:
            return
        service = cls.env["product.product"].create(
            {
                "name": "Service contract",
                "type": "service",
                "invoice_policy": "delivery",
                "service_type": "timesheet",
                "list_price": 90,
            }
        )
        cls.sale = cls.env["sale.order"].create(
            {
                "partner_id": cls.customer.id,
                "order_line": [(0, 0, {"product_id": service.id})],
            }
        )
        cls.sale.action_confirm()
        cls.sale_line = cls.sale.order_line
        cls.project, cls.contract, cls.internal = cls.env["project.project"].create(
            [
                {
                    "name": name,
                    "allow_timesheets": True,
                    "allow_billable": billable,
                    "partner_id": cls.customer.id,
                }
                for name, billable in (
                    ("Visits", True),
                    ("Contract", True),
                    ("Internal", False),
                )
            ]
        )
        cls.contract.sale_line_id = cls.sale_line

    def new_order(self, **values):
        if self.sales:
            values.setdefault("project_id", self.project.id)
        order = self.order(person=self.tech, **values)
        order.person_ids = self.other
        return order

    def work(self, order, hours, user=None):
        order = order.with_user(user or self.tech_user)
        before = order.sudo().pan_timesheet_ids
        if self.clock.hour + hours > 20:  # not into the night: Stop would ask
            type(self).clock = self.clock.replace(hour=8, minute=0) + timedelta(days=1)
        with self.at(self.clock):
            order.pan_action_start()
        type(self).clock += timedelta(hours=hours)
        with self.at(self.clock):
            order.pan_action_stop()
        type(self).clock += timedelta(minutes=5)
        return (order.sudo().pan_timesheet_ids - before).with_user(self.env.user)

    def complete(self, order):
        order.action_complete()
        return order

    def reopen(self, order):
        order.stage_id = self.env.ref("pan_field_service.fsm_stage_in_progress")

    def bill(self, order):
        known = order.invoice_ids
        order.pan_action_create_invoice()
        return order.invoice_ids - known

    def credit(self, invoice, modify=False, post=True, quantity=None, price=None):
        """The Credit Note button of the invoice."""
        if invoice.state == "draft":
            invoice.action_post()
        wizard = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=invoice.ids)
            .create({"journal_id": invoice.journal_id.id})
        )
        action = wizard.modify_moves() if modify else wizard.refund_moves()
        move = self.env["account.move"].browse(action["res_id"])
        if quantity is not None:
            move.invoice_line_ids.quantity = quantity
        if price is not None:
            move.invoice_line_ids.price_unit = price
        if post and not modify:
            move.action_post()
        return move

    def offered(self, order):
        order.invalidate_recordset()
        hours = order._pan_hours_to_invoice()
        if order.stage_id.is_invoiceable:
            self.assertEqual(order.pan_to_invoice, hours > 0)
        return hours


@tagged("post_install", "-at_install")
class TestCorrections(BillingCase):
    """A timesheet line and Time worked are one number."""

    def test_a_forgotten_stop_on_a_sales_order(self):
        if not self.sales:
            return
        order = self.new_order(project_id=self.contract.id)
        line = self.work(order, 10)
        line.unit_amount = 2
        self.complete(order)
        self.assertEqual(self.sale_line.qty_delivered, 2)
        self.assertEqual(self.offered(order), 0)
        self.assertEqual(order.pan_duration, 2)

    def test_a_deleted_line(self):
        if not self.sales:
            return
        order = self.new_order(project_id=self.contract.id)
        self.work(order, 10).unlink()
        self.complete(order)
        self.assertEqual(self.sale_line.qty_delivered, 0)
        self.assertEqual(self.offered(order), 0)

    def test_a_raised_line_hides_no_other_hours(self):
        if not self.sales:
            return
        order = self.new_order()
        line = self.work(order, 1)
        line.so_line = self.sale_line
        self.work(order, 2, self.other_user)
        line.unit_amount = 3
        self.complete(order)
        self.assertEqual(self.sale_line.qty_delivered, 3)
        self.assertEqual(self.offered(order), 2)

    def test_a_corrected_line_without_a_sales_order(self):
        if not self.timesheets:
            return
        order = self.new_order()
        self.work(order, 10).unit_amount = 2
        self.complete(order)
        self.assertEqual(self.offered(order), 2)
        self.assertEqual(self.bill(order).invoice_line_ids.quantity, 2)

    def test_the_office_corrects_the_order(self):
        """In one place, and never the same mistake twice."""
        order = self.new_order()
        line = self.work(order, 10)
        planner = new_test_user(
            self.env, login="planner", groups="fieldservice.group_fsm_dispatcher"
        )
        order.with_user(planner).pan_duration = 2
        self.assertEqual(order.pan_duration, 2)
        if not self.timesheets:
            return
        self.assertEqual(line.unit_amount, 2)
        line.unit_amount = 3
        self.assertEqual(order.pan_duration, 3)
        self.work(order, 1, self.other_user)
        with self.assertRaisesRegex(UserError, "several timesheet lines"):
            order.with_user(planner).pan_duration = 5
        self.assertEqual(order.pan_duration, 4)

    def test_hours_without_a_line_come_off_first(self):
        if not self.timesheets:
            return
        order = self.new_order()
        order.pan_duration = 1.5  # nobody pressed Start
        line = self.work(order, 2)
        self.assertEqual(order.pan_duration, 3.5)
        order.pan_duration = 3
        self.assertEqual(line.unit_amount, 2)
        order.pan_duration = 4
        self.assertEqual(line.unit_amount, 3)
        order.pan_duration = 0.5
        self.assertEqual(line.unit_amount, 0.5)

    def test_a_line_that_goes_to_another_order(self):
        if not self.timesheets:
            return
        order, right = self.new_order(), self.new_order()
        line = self.work(order, 2)
        line.pan_fsm_order_id = right
        self.assertEqual((order.pan_duration, right.pan_duration), (0, 2))

    def test_a_line_that_goes_to_another_project(self):
        if not self.sales:
            return
        order = self.new_order()
        line = self.work(order, 2)
        self.complete(order)
        line.project_id = self.contract
        self.assertEqual(self.sale_line.qty_delivered, 2)
        self.assertEqual(self.offered(order), 0)
        line.project_id = self.internal
        self.assertEqual(self.sale_line.qty_delivered, 0)
        self.assertEqual(self.offered(order), 2)

    def test_invoiced_hours_do_not_go_on_a_sales_order(self):
        if not self.sales:
            return
        order = self.new_order()
        line = self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        with (
            self.assertRaisesRegex(UserError, "on its own invoice"),
            self.env.cr.savepoint(),
        ):
            line.so_line = self.sale_line
        # By way of a project that is not billed, where Sales Timesheets
        # forgets that the line was set by hand.
        line.project_id = self.internal
        line.project_id = self.contract
        self.env.flush_all()
        self.assertFalse(line.so_line)
        self.assertEqual(self.sale_line.qty_delivered, 0)
        self.credit(invoice)
        line.so_line = self.sale_line
        self.assertEqual(self.offered(order), 0)

    def test_a_sales_order_cancelled_after_its_invoice(self):
        if not self.sales:
            return
        order = self.new_order(project_id=self.contract.id)
        self.work(order, 2)
        self.complete(order)
        self.sale._create_invoices().action_post()
        self.sale._action_cancel()
        self.assertEqual(self.offered(order), 0)

    def test_a_sales_order_that_comes_back(self):
        if not self.sales:
            return
        order = self.new_order(project_id=self.contract.id)
        self.work(order, 2)
        self.complete(order)
        self.sale._action_cancel()
        self.assertEqual(self.bill(order).invoice_line_ids.quantity, 2)
        self.sale.action_draft()
        self.sale.action_confirm()
        self.env.flush_all()
        self.assertEqual(self.sale_line.qty_delivered, 0)


@tagged("post_install", "-at_install")
class TestOnlyTheClock(BillingCase):
    """Over RPC, with any context: nobody puts hours on an order but Stop."""

    def setUp(self):
        super().setUp()
        if not self.timesheets:
            self.skipTest("hr_timesheet is not installed")
        self.tech_user.group_ids += self.env.ref("hr_timesheet.group_hr_timesheet_user")
        self.theirs = self.order(person=self.other)
        self.own_project = self.env["project.project"].create(
            {"name": "Own hours", "allow_timesheets": True}
        )
        self.vals = {
            "name": "Mine",
            "project_id": self.own_project.id,
            "employee_id": self.tech_user.employee_id.id,
            "unit_amount": 5,
        }
        self.forged = {
            "pan_clock": True,
            "su": True,
            "default_pan_fsm_order_id": self.theirs.id,
            "default_pan_from_clock": True,
        }

    def lines(self, **context):
        return (
            self.env["account.analytic.line"]
            .with_user(self.tech_user)
            .with_context(**context)
        )

    def assert_untouched(self):
        self.env.invalidate_all()
        self.assertFalse(self.theirs.pan_duration)
        self.assertFalse(self.theirs.pan_timesheet_ids)

    def test_create(self):
        link = {"pan_fsm_order_id": self.theirs.id}
        for extra in (link, {"pan_from_clock": True}, {**link, "pan_from_clock": True}):
            for context in ({}, self.forged):
                with (
                    self.subTest(extra=extra, context=context),
                    self.assertRaises(AccessError),
                ):
                    self.lines(**context).create({**self.vals, **extra})
        self.assert_untouched()

    def test_defaults_in_the_context(self):
        line = self.lines(**self.forged).create(self.vals)
        self.assertFalse(line.sudo().pan_fsm_order_id)
        self.assertFalse(line.sudo().pan_from_clock)
        # Nor when some other flow makes the line as superuser.
        line = self.lines(**self.forged).sudo().create(self.vals)
        self.assertFalse(line.pan_fsm_order_id)
        self.assert_untouched()

    def test_write(self):
        line = self.lines().create(self.vals)
        for vals in ({"pan_fsm_order_id": self.theirs.id}, {"pan_from_clock": True}):
            for context in ({}, self.forged):
                with (
                    self.subTest(vals=vals, context=context),
                    self.assertRaises(AccessError),
                ):
                    line.with_context(**context).write(vals)
        self.assert_untouched()
        order = self.new_order()
        mine = self.work(order, 1).with_user(self.tech_user)
        with self.assertRaises(AccessError):
            mine.pan_fsm_order_id = False
        mine.unit_amount = 2  # what they may
        self.assertEqual(order.pan_duration, 2)

    def test_copy_and_import(self):
        line = self.lines().create(self.vals)
        with self.assertRaises(AccessError):
            line.copy({"pan_fsm_order_id": self.theirs.id, "pan_from_clock": True})
        stopped = self.work(self.new_order(), 1).with_user(self.tech_user)
        self.assertFalse(stopped.copy().sudo().pan_fsm_order_id)
        xmlid = "__export__.my_line"
        self.env["ir.model.data"]._update_xmlids([{"xml_id": xmlid, "record": line}])
        for names, row in (
            (["id", "pan_from_clock"], [xmlid, "1"]),
            (["id", "pan_fsm_order_id/.id"], [xmlid, str(self.theirs.id)]),
        ):
            with self.subTest(names=names):
                try:
                    result = self.lines(**self.forged).load(names, [row])
                    self.assertFalse(result["ids"])
                except AccessError:
                    pass
        self.assert_untouched()

    def test_by_way_of_an_order(self):
        """A technician writes on their own order."""
        order = self.new_order().with_user(self.tech_user)
        line = self.lines().create(self.vals)
        for command in ((4, line.id), (0, 0, {**self.vals, "pan_from_clock": True})):
            with self.subTest(command=command), self.assertRaises(AccessError):
                order.with_context(**self.forged).write(
                    {"pan_timesheet_ids": [command]}
                )
                self.env.flush_all()

    def test_the_migration_writes_as_superuser(self):
        line = self.lines().create(self.vals)
        line.sudo().pan_fsm_order_id = self.theirs
        self.assertEqual(self.theirs.pan_timesheet_ids, line.sudo())
        self.assertFalse(self.theirs.pan_duration)  # hours of before

    def test_a_forged_context_on_the_order(self):
        """The order and its line stay one number."""
        planner = new_test_user(
            self.env, login="planner", groups="fieldservice.group_fsm_dispatcher"
        )
        order = self.new_order()
        line = self.work(order, 2)
        order.with_user(planner).with_context(pan_clock=True).pan_duration = 1
        self.assertEqual(line.unit_amount, 1)


@tagged("post_install", "-at_install")
class TestInvoicedHours(BillingCase):
    def test_after_a_credit_note(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        note = self.credit(invoice, post=False)
        self.assertEqual(self.offered(order), 0)  # it may still be thrown away
        note.action_post()
        self.assertIn(order, note.fsm_order_ids)
        self.assertEqual(self.offered(order), 2)
        self.assertEqual(self.bill(order).invoice_line_ids.quantity, 2)
        self.assertEqual(self.offered(order), 0)

    def test_half_a_credit_note(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        self.credit(self.bill(order), quantity=0.5)
        self.assertEqual(self.offered(order), 0.5)

    def test_a_discount_gives_no_hours_back(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        self.credit(self.bill(order), price=10)
        self.assertEqual(self.offered(order), 0)

    def test_credited_twice(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        self.credit(invoice)
        self.credit(invoice)
        self.bill(order)
        self.assertEqual(self.offered(order), 0)

    def test_reverse_and_create_invoice(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        new = self.credit(invoice, modify=True)
        self.assertEqual(new.move_type, "out_invoice")
        self.assertIn(new, order.invoice_ids)
        self.assertEqual(self.offered(order), 0)
        new.unlink()
        self.assertEqual(self.offered(order), 2)

    def test_extra_hours_after_reopening(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        first = self.bill(order)
        self.reopen(order)
        self.work(order, 0.75, self.other_user)
        self.complete(order)
        self.assertEqual(self.offered(order), 0.75)
        known = order.invoice_ids
        action = order.pan_action_create_invoice()
        second = order.invoice_ids - known
        self.assertEqual(action["res_id"], second.id)
        self.assertEqual(second.invoice_line_ids.quantity, 0.75)
        self.assertEqual(first.invoice_line_ids.quantity, 2)

    def test_a_price_for_the_whole_work(self):
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        invoice.invoice_line_ids.write(
            {
                "product_uom_id": self.env.ref("uom.product_uom_unit").id,
                "quantity": 1,
                "price_unit": 250,
            }
        )
        self.assertEqual(self.offered(order), 0)
        self.credit(invoice)
        self.assertEqual(self.offered(order), 2)

    def test_a_bookkeeper_makes_the_credit_note(self):
        """Without any field service right."""
        order = self.new_order()
        self.work(order, 2)
        self.complete(order)
        invoice = self.bill(order)
        keeper = new_test_user(
            self.env, login="keeper", groups="account.group_account_invoice"
        )
        self.credit(invoice.with_user(keeper).with_env(self.env(user=keeper)))
        self.assertEqual(self.offered(order), 2)


@tagged("post_install", "-at_install")
class TestAnyOrderOfEvents(BillingCase):
    """Random starts, stops, corrections, deletions, invoices, credit notes and
    reopenings. The test keeps its own books: what was worked, and what is on
    which invoice. Every hour is billed at most once, and once everything is
    invoiced exactly once."""

    ROUNDS = 12
    STEPS = 25
    # Three numbers with two decimals each: what is offered, and what the sales
    # order delivered before and after.
    CENT = 0.0151

    def invoiced(self, order):
        """Read from the invoices, not from what the module makes of them."""
        moves = self.moves.exists()
        invoices = moves.filtered(
            lambda m: m.move_type == "out_invoice" and m.state != "cancel"
        )
        notes = moves.filtered(
            lambda m: m.move_type == "out_refund" and m.state == "posted"
        )
        return sum(invoices.invoice_line_ids.mapped("quantity")) - sum(
            notes.invoice_line_ids.mapped("quantity")
        )

    def on_sales_order(self, order):
        if not self.sales:
            return 0
        self.env.flush_all()
        return self.sale_line.qty_delivered - self.delivered_before

    def check(self, order, seen):
        worked = sum(self.lines.values()) + self.by_hand
        self.assertAlmostEqual(order.pan_duration, worked, 4, seen)
        billed = self.on_sales_order(order) + self.invoiced(order)
        rest = max(worked - billed, 0)
        self.assertAlmostEqual(self.offered(order), rest, delta=self.CENT, msg=seen)
        return worked, billed

    def step(self, rng, order):
        closed = order.is_closed
        choices = ["bill"] * 2 + ["reopen"] if closed else ["work"] * 3 + ["complete"]
        live = self.moves.exists()
        drafts = live.filtered(lambda m: m.state == "draft")
        posted = live.filtered(
            lambda m: (
                m.move_type == "out_invoice"
                and m.state == "posted"
                and not m.reversal_move_ids
            )
        )
        choices += ["correct", "correct"]
        choices += ["delete", "sell"] if self.lines else []
        choices += ["throw", "cancel", "post"] if drafts else []
        choices += ["credit", "modify", "part"] if posted else []
        what = rng.choice(choices)
        if what == "work":
            hours = rng.randint(60, 5 * 3600) / 3600
            user = rng.choice([self.tech_user, self.other_user])
            line = self.work(order, hours, user)
            if line:
                self.lines[line] = hours
            else:
                self.by_hand += hours
        elif what == "complete":
            self.complete(order)
        elif what == "reopen":
            self.reopen(order)
        elif what == "correct":
            hours = rng.randint(0, 5 * 3600) / 3600
            if self.lines:
                line = rng.choice(list(self.lines))
                line.unit_amount = hours
                self.lines[line] = hours
            elif not self.timesheets:
                order.pan_duration = self.by_hand = hours
        elif what == "delete":
            line = rng.choice(list(self.lines))
            line.unlink()
            del self.lines[line]
        elif what == "sell" and self.sales:
            line = rng.choice(list(self.lines))
            how = rng.randint(0, 3)
            if how == 0:
                line.so_line = self.sale_line
            elif how == 1:
                line.so_line = False
            else:
                line.project_id = rng.choice([self.contract, self.internal])
        elif what == "bill":
            worked, billed = self.check(order, "before Create invoice")
            if worked - billed > self.CENT:
                self.moves |= self.bill(order)
                _worked, billed = self.check(order, "after Create invoice")
                self.assertAlmostEqual(billed, worked, delta=self.CENT)
            elif not self.offered(order):
                with self.assertRaises(UserError):
                    order.pan_action_create_invoice()
        elif what == "throw":
            rng.choice(list(drafts)).unlink()
        elif what == "cancel":
            rng.choice(list(drafts)).button_cancel()
        elif what == "post":
            rng.choice(list(drafts)).action_post()
        elif what in ("credit", "modify", "part"):
            invoice = rng.choice(list(posted))
            quantity = None
            if what == "part":
                quantity = round(invoice.invoice_line_ids.quantity * rng.random(), 2)
            made = self.credit(invoice, modify=what == "modify", quantity=quantity)
            self.moves |= made | invoice.reversal_move_ids
        return what

    def test_every_hour_is_billed_once(self):
        for seed in range(self.ROUNDS):
            rng = random.Random(seed)
            order = self.new_order()
            self.lines, self.by_hand = {}, 0
            self.moves = self.env["account.move"]
            self.delivered_before = self.sale_line.qty_delivered if self.sales else 0
            seen = [f"seed {seed}"]
            for _ in range(self.STEPS):
                try:
                    with self.env.cr.savepoint():
                        seen.append(self.step(rng, order))
                except UserError as error:
                    # Only this: an hour on an invoice does not go on a sales order.
                    self.assertIn("on its own invoice", str(error), seen)
                    self.env.invalidate_all()
                    seen.append("refused")
                self.check(order, seen)
            # Everything invoiced. What was corrected down after its invoice
            # takes a credit note first.
            if not order.is_closed:
                self.complete(order)
            worked, billed = self.check(order, seen)
            if billed > worked + self.CENT:
                for move in self.moves.exists():
                    if move.move_type != "out_invoice" or move.state == "cancel":
                        continue
                    if move.state == "draft":
                        move.unlink()
                        continue
                    left = move.invoice_line_ids.quantity - sum(
                        move.reversal_move_ids.filtered(
                            lambda m: m.state == "posted"
                        ).invoice_line_ids.mapped("quantity")
                    )
                    if left > 0:
                        self.moves |= self.credit(move, quantity=left)
                self.check(order, seen)
            if self.offered(order):
                self.moves |= self.bill(order)
            worked, billed = self.check(order, seen)
            self.assertAlmostEqual(billed, worked, delta=self.CENT, msg=seen)
            with self.assertRaises(UserError):
                order.pan_action_create_invoice()
