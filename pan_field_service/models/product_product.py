# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class ProductProduct(models.Model):
    _inherit = "product.product"

    def _pan_sales_taxes(self, company):
        """What an invoice of this company starts from, before the fiscal
        position: the taxes of the product, else those of its account."""
        self.ensure_one()
        product = self.sudo().with_company(company)
        ours = self.env["account.tax"]._check_company_domain(company)
        taxes = product.taxes_id.filtered_domain(ours)
        if not taxes:
            account = product._get_product_accounts()["income"]
            taxes = account.tax_ids.filtered(lambda t: t.type_tax_use == "sale")
        return taxes

    def _pan_older_than_sales_taxes(self, company):
        """Whether it was made before the company had a sales tax: then nobody
        took the tax off, it never got one."""
        taxes = self.env["account.tax"].sudo().with_context(active_test=False)
        first = taxes.search(
            [
                *taxes._check_company_domain(company),
                ("type_tax_use", "=", "sale"),
            ],
            order="create_date",
            limit=1,
        )
        return bool(first) and self.sudo().create_date <= first.create_date
