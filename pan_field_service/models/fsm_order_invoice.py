# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, RedirectWarning, UserError
from odoo.fields import Domain
from odoo.tools import float_compare, float_round

from . import languages

HOUR_PRODUCT = "pan_field_service.product_field_service_hour"


class FSMOrder(models.Model):
    """Create invoice: every hour worked and every material is billed once.

    Time worked, less what a sales order bills, less what is invoiced
    already. Time worked follows the timesheet lines (see
    account_analytic_line.py), so a correction there counts here.
    ``fieldservice_account`` links the invoice lines to the order.
    """

    _inherit = "fsm.order"

    pan_to_invoice = fields.Boolean(
        compute="_compute_pan_to_invoice",
        search="_search_pan_to_invoice",
        compute_sudo=True,
    )

    @api.depends(
        "stage_id.is_invoiceable",
        "invoice_lines.move_id.state",
        "invoice_lines.quantity",
        "pan_duration",
        "pan_timesheet_ids.unit_amount",
        "pan_material_ids.quantity",
    )
    def _compute_pan_to_invoice(self):
        for order in self:
            order.pan_to_invoice = order.stage_id.is_invoiceable and (
                order._pan_hours_to_invoice() > 0
                or bool(order._pan_materials_to_invoice())
            )

    def _search_pan_to_invoice(self, operator, value):
        """Every Done order with something on it, less what is billed."""
        if operator != "in":
            return NotImplemented
        maybe = self.sudo().search(
            Domain("stage_id.is_invoiceable", "=", True)
            & (Domain("pan_duration", ">", 0) | Domain("pan_material_ids", "!=", False))
        )
        ids = maybe.filtered("pan_to_invoice").ids
        return Domain("id", "in" if True in value else "not in", ids)

    def _pan_materials_to_invoice(self):
        """The materials not on an invoice yet, with how many."""
        left = {m: m._pan_to_invoice() for m in self.sudo().pan_material_ids}
        return {material: count for material, count in left.items() if count}

    def _pan_clock_lines(self, on_sales_order):
        """The timesheet lines Stop made: those that a sales order bills, or
        the others. The Sales app adds the line's sales order item."""
        lines = self.sudo().pan_timesheet_ids.filtered("pan_from_clock")
        sold = lines.filtered(lambda line: line._pan_on_sales_order())
        return sold if on_sales_order else lines - sold

    def _pan_hours_to_invoice(self):
        self.ensure_one()
        invoiced, has_a_price = self._pan_invoiced()
        if has_a_price or self._pan_sold():
            return 0
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        sold = sum(self._pan_clock_lines(on_sales_order=True).mapped("unit_amount"))
        # Rounded before the invoices come off: they hold rounded hours.
        hours = float_round(self.pan_duration - sold, precision_digits=digits)
        return max(float_round(hours - invoiced, precision_digits=digits), 0)

    def _pan_sold(self):
        """Whether the work was sold as it is: the sales order that this work
        order came from bills it (OCA fieldservice_sale)."""
        if "sale_line_id" not in self._fields:
            return False
        order = self.sudo()
        # One work order for all of a sales order has no line of its own.
        lines = order.sale_line_id or order.sale_id.order_line.filtered(
            lambda li: li.product_id.field_service_tracking == "sale"
        )
        return any(line.state != "cancel" for line in lines)

    def _pan_invoiced(self):
        """The hours on this order's invoices less those credited, and whether
        an invoice has a price for the work as a whole.

        A draft invoice counts, a draft credit note does not: either may be
        thrown away, and no hour may be billed twice by then. An invoice is
        credited at most in full, and a credit note at a lower price than the
        invoice is a discount: it gives no hours back.
        """
        lines = self.sudo().invoice_lines
        lines = lines.filtered(lambda li: not li.pan_fsm_material_id)
        total, has_a_price = 0, False
        for invoice in lines.move_id:
            if invoice.move_type != "out_invoice" or invoice.state == "cancel":
                continue
            billed = lines.filtered(lambda li, m=invoice: li.move_id == m)
            credited = lines.filtered(
                lambda li, m=invoice: (
                    li.move_id.move_type == "out_refund"
                    and li.move_id.state == "posted"
                    and li.move_id.reversed_entry_id == m
                )
            )
            hourly = billed.filtered(lambda li: li._pan_is_hours())
            lowest = min((li._pan_unit_price() for li in hourly), default=0)
            digits = invoice.currency_id.decimal_places
            back = credited.filtered(
                lambda li, low=lowest, d=digits: (
                    li._pan_is_hours()
                    and float_compare(li._pan_unit_price(), low, precision_digits=d)
                    >= 0
                )
            )
            total += max(
                sum(li._pan_hours() for li in hourly)
                - sum(li._pan_hours() for li in back),
                0,
            )
            whole = billed - hourly
            whole_back = credited.filtered(lambda li: not li._pan_is_hours())
            if sum(whole.mapped("quantity")) > sum(whole_back.mapped("quantity")):
                has_a_price = True
        return total, has_a_price

    @api.model
    def _pan_hour_product(self):
        """Empty when somebody deleted it."""
        product = self.env.ref(HOUR_PRODUCT, raise_if_not_found=False)
        return product or self.env["product.product"]

    def _pan_ask_about_tax(self, company, products):
        """Forgotten more often than meant: whoever invoices decides."""
        if not company._pan_sales_tax():
            return False
        bare = products.filtered(lambda p: not p._pan_sales_taxes(company))
        if not bare:
            return False
        question = self.env["pan.fsm.no.tax"].create(
            {"order_id": self.id, "product_ids": [Command.set(bare.ids)]}
        )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("No sales tax"),
            "res_model": question._name,
            "res_id": question.id,
            "views": [(False, "form")],
            "target": "new",
        }

    def _pan_ask_hourly_rate(self, product):
        """To the form of the product, for who may save it."""
        name = product.name if product else self.env._("Field service work")
        if not self.env["product.product"].has_access("write"):
            raise UserError(
                self.env._(
                    "%s has no price yet. Ask someone who may change products to set your hourly rate.",
                    name,
                )
            )
        action = {
            "type": "ir.actions.act_window",
            "res_model": "product.product",
            "views": [(False, "form")],
        }
        if product:
            raise RedirectWarning(
                self.env._("%s has no price yet. Set your hourly rate first.", name),
                {**action, "res_id": product.id},
                self.env._("Set the price"),
            )
        # Somebody deleted it: a new one, to put the price on.
        product = self.env["product.product"].create(
            {
                "name": name,
                "type": "service",
                "uom_id": self.env.ref("uom.product_uom_hour").id,
                "list_price": 0,
                "purchase_ok": False,
            }
        )
        self.env["ir.model.data"].sudo()._update_xmlids(
            [{"xml_id": HOUR_PRODUCT, "record": product, "noupdate": True}]
        )
        return {**action, "res_id": product.id}

    def pan_action_create_invoice(self):
        return self._pan_create_invoice()

    def _pan_create_invoice(self, without_tax=False):
        self.ensure_one()
        self.check_access("read")
        # Who invoices may read the order, not its stage or location.
        order = self.sudo()
        if not order.stage_id.is_invoiceable:
            raise UserError(self.env._("Finish the work order before you invoice it."))
        # Of two people who press the button together the database makes the
        # second one start over, and see the invoice of the first.
        self.env.cr.execute("UPDATE fsm_order SET id = id WHERE id = %s", [self.id])
        hours = self._pan_hours_to_invoice()
        materials = self._pan_materials_to_invoice()
        if not hours and not materials:
            self._pan_say_why_nothing_is_left()
        company = self.company_id or self.env.company
        customer = order.location_id.owner_id.with_env(self.env)
        invoice_to = customer.browse(customer.address_get(["invoice"])["invoice"])
        lines = []
        if hours:
            product = self._pan_hour_product()
            if not product or not product.lst_price:
                return self._pan_ask_hourly_rate(product)
            lang = languages.reads(self.env, invoice_to, company)
            product = product.with_context(lang=lang)
            name = product.env._(
                "%(product)s, work order %(order)s",
                product=product.name,
                order=self.name,
            )
            lines.append({"product_id": product.id, "name": name, "quantity": hours})
        for material, count in materials.items():
            lines.append(
                {
                    "product_id": material.product_id.id,
                    "product_uom_id": material.product_id.uom_id.id,
                    "quantity": count,
                    "price_unit": material.price_unit,
                    "discount": material.discount,
                    "pan_fsm_material_id": material.id,
                }
            )
        products = self.env["product.product"].browse(li["product_id"] for li in lines)
        question = not without_tax and self._pan_ask_about_tax(company, products)
        if question:
            return question
        vals = {}
        home, site = company.account_fiscal_country_id, order.location_id.partner_id
        if home and site.country_id == home and invoice_to.country_id != home:
            # Work in our own country, for a customer abroad, is taxed here.
            vals["partner_shipping_id"] = site.id
        move = (
            self.env["account.move"]
            .with_company(company)
            .create(
                {
                    "move_type": "out_invoice",
                    "company_id": company.id,
                    "partner_id": invoice_to.id,
                    "invoice_origin": self.name,
                    "invoice_line_ids": [Command.create(line) for line in lines],
                    **vals,
                }
            )
        )
        move.invoice_line_ids._pan_price_for_fiscal_position()
        # Who may make the invoice may link it, also on a signed order.
        links = [Command.link(line.id) for line in move.invoice_line_ids]
        self.sudo().invoice_lines = links
        billed = self._pan_clock_lines(on_sales_order=False)
        if "is_so_line_edited" in billed._fields:
            # A sales order set on the project later, or one that comes back
            # from Cancelled, does not take them again.
            billed.write({"is_so_line_edited": True, "so_line": False})
        return self._pan_open_invoice(move)

    def _pan_open_invoice(self, move):
        """The new one, also when the order has others."""
        action = self.action_view_invoices()
        action.pop("domain", None)
        view = self.env.ref("account.view_move_form")
        return {**action, "views": [(view.id, "form")], "res_id": move.id}

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("invoice_lines") for vals in vals_list):
            self._pan_check_invoicing()
        return super().create(vals_list)

    def _pan_check_invoicing(self):
        """Which invoice bills an order decides what is left to bill."""
        right = "account.group_account_invoice"
        if not self.env.su and not self.env.user.has_group(right):
            raise AccessError(
                self.env._(
                    "Linking an invoice to a work order takes a right in Invoicing."
                )
            )

    def _pan_say_why_nothing_is_left(self):
        invoiced, has_a_price = self._pan_invoiced()
        materials = self.sudo().pan_material_ids
        if invoiced or has_a_price or any(m._pan_invoiced() for m in materials):
            raise UserError(self.env._("This work order already has an invoice."))
        if self._pan_sold() or self._pan_clock_lines(on_sales_order=True):
            raise UserError(
                self.env._(
                    "The hours on this work order are on a sales order. Invoice them there."
                )
            )
        raise UserError(
            self.env._(
                "No time was recorded on this work order. Fill in Time worked under Execution first."
            )
        )
