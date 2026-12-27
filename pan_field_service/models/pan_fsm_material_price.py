# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.tools import float_compare, float_round
from odoo.tools.sql import column_exists, create_column, table_exists

# The office. A technician does not see what the customer pays.
SEES_PRICES = "fieldservice.group_fsm_dispatcher,account.group_account_invoice"


class PanFsmMaterial(models.Model):
    """What the customer pays for a material: the price of their pricelist with
    the Sales app, else the sales price, until the office gives another one."""

    _inherit = "pan.fsm.material"

    currency_id = fields.Many2one(
        "res.currency", compute="_compute_currency_id", compute_sudo=True
    )
    price_unit = fields.Float(
        string="Unit Price",
        compute="_compute_price_unit",
        store=True,
        readonly=False,
        precompute=True,
        digits="Product Price",
        groups=SEES_PRICES,
    )
    discount = fields.Float(string="Disc.%", digits="Discount", groups=SEES_PRICES)
    # The product and the price we gave it: another price is the office's, and so
    # is one without a price here.
    price_auto = fields.Char(
        string="Automatic Price",
        compute="_compute_price_unit",
        store=True,
        precompute=True,
        groups=SEES_PRICES,
    )
    price_subtotal = fields.Monetary(
        string="Amount", compute="_compute_price_subtotal", groups=SEES_PRICES
    )

    def _auto_init(self):
        """An update gives the materials of before their price in SQL, once: what
        the last invoice says, else the sales price, which is what Create
        invoice took. Per record in Python this takes minutes on a large
        database."""
        cr = self.env.cr
        fill = table_exists(cr, self._table) and not column_exists(
            cr, self._table, "price_unit"
        )
        if fill:
            create_column(cr, self._table, "price_unit", "numeric")
            create_column(cr, self._table, "price_auto", "varchar")
        res = super()._auto_init()
        if fill:
            cr.execute(FILL)
        return res

    @api.model_create_multi
    def create(self, vals_list):
        """A price that comes along was given: it stays when the number changes."""
        return super().create(
            [
                {**vals, "price_auto": f"{vals.get('product_id')}|"}
                if "price_unit" in vals and not vals.get("price_auto")
                else vals
                for vals in vals_list
            ]
        )

    @api.depends("order_id.company_id")
    def _compute_currency_id(self):
        for material in self:
            company = material.order_id.company_id or self.env.company
            material.currency_id = company.currency_id

    @api.depends("product_id", "quantity")
    def _compute_price_unit(self):
        digits = self.env["decimal.precision"].precision_get("Product Price")
        for material in self:
            product = material.product_id
            before, _sep, price = (material.price_auto or "").partition("|")
            if (
                before
                and before == str(product._origin.id)
                and (
                    not price
                    or float_compare(
                        material.price_unit, float(price), precision_digits=digits
                    )
                )
            ):
                material.price_unit = material.price_unit
                continue
            prices = material.order_id._pan_prices(product, material.quantity)
            price = float_round(
                prices.get(product._origin.id, 0), precision_digits=digits
            )
            material.price_unit = price
            material.price_auto = f"{product._origin.id}|{price!r}"

    @api.depends("quantity", "price_unit", "discount")
    def _compute_price_subtotal(self):
        for material in self:
            amount = material.quantity * material.price_unit
            amount *= 1 - material.discount / 100
            material.price_subtotal = (
                material.currency_id.round(amount) if material.currency_id else amount
            )


FILL = """
    WITH billed AS (
        SELECT DISTINCT ON (line.pan_fsm_material_id)
               line.pan_fsm_material_id AS id, line.price_unit, line.discount
          FROM account_move_line line
          JOIN account_move move ON move.id = line.move_id
         WHERE line.pan_fsm_material_id IS NOT NULL
           AND move.move_type = 'out_invoice' AND move.state <> 'cancel'
      ORDER BY line.pan_fsm_material_id, line.id DESC
    ), extra AS (
        SELECT rel.product_product_id AS id, SUM(value.price_extra) AS price
          FROM product_variant_combination rel
          JOIN product_template_attribute_value value
            ON value.id = rel.product_template_attribute_value_id
      GROUP BY rel.product_product_id
    ), price AS (
        SELECT material.id, material.product_id,
               COALESCE(template.list_price, 0) + COALESCE(extra.price, 0) AS price,
               billed.price_unit AS billed_price, billed.discount
          FROM pan_fsm_material material
          JOIN product_product product ON product.id = material.product_id
          JOIN product_template template ON template.id = product.product_tmpl_id
     LEFT JOIN extra ON extra.id = product.id
     LEFT JOIN billed ON billed.id = material.id
    )
    UPDATE pan_fsm_material material
       SET price_unit = COALESCE(price.billed_price, price.price),
           discount = COALESCE(price.discount, 0),
           price_auto = price.product_id || '|' || price.price
      FROM price
     WHERE price.id = material.id
"""


class FSMOrder(models.Model):
    _inherit = "fsm.order"

    pan_material_count = fields.Float(
        string="Products",
        compute="_compute_pan_material_count",
        digits="Product Unit",
    )

    @api.depends("pan_material_ids.quantity")
    def _compute_pan_material_count(self):
        for order in self:
            order.pan_material_count = sum(order.pan_material_ids.mapped("quantity"))

    def _pan_prices(self, products, quantity=1):
        """Per product id what one costs this customer today, in the currency of
        the company, which is that of the invoice."""
        order = self.sudo()
        company = order.company_id or self.env.company
        products = products.sudo().with_company(company)
        currency = company.currency_id
        pricelist = self.env["product.pricelist"]
        if self.env.get("sale.order") is not None:
            customer = order.location_id.owner_id.with_company(company)
            pricelist = customer.property_product_pricelist
        if pricelist:
            return pricelist._get_products_price(
                products, quantity or 1, currency=currency, date=fields.Datetime.now()
            )
        today = fields.Date.context_today(self)
        return {
            product.id: product.currency_id._convert(
                product.lst_price, currency, company, today, round=False
            )
            for product in products
        }
