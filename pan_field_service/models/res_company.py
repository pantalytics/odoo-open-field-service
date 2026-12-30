# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Set once, when the stages of the setup become everybody's.
    pan_own_stages = fields.Boolean(
        string="Own work order stages",
        help="Work orders start in this company's own first stage, not in New.",
    )
    pan_mail_appointment = fields.Boolean(string="Mail appointments")

    def write(self, vals):
        """A chart of accounts, or somebody, gives a company its first sales
        tax. Odoo then leaves a product without any tax alone; ours was only
        too early."""
        new = self.browse()
        if vals.get("account_sale_tax_id"):
            new = self.filtered(lambda company: not company._pan_sales_tax())
        res = super().write(vals)
        new._pan_tax_labour()
        return res

    def _pan_sales_tax(self):
        """The default sales tax; a branch goes by its head office."""
        company = self.sudo()
        return company.account_sale_tax_id or company.root_id.account_sale_tax_id

    def _pan_tax_labour(self):
        """The default sales tax on the hours, where they have none."""
        product = self.env["fsm.order"]._pan_hour_product().sudo()
        for company in self.sudo() if product else self.browse():
            owner = product.company_id
            if owner and owner not in company.parent_ids:
                continue
            if company._pan_sales_tax() and not product._pan_sales_taxes(company):
                holder = company if company.account_sale_tax_id else company.root_id
                product.product_tmpl_id._force_default_sale_tax(holder)
