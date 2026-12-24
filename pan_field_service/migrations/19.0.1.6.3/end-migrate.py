# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from markupsafe import Markup

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """The hours had no sales tax where this module came before the chart of
    accounts. They get it, and the invoices made without are named: those are
    for a person to correct."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    product = env["fsm.order"]._pan_hour_product()
    for company in env["res.company"].with_context(active_test=False).search([]):
        if not company._pan_sales_tax():
            continue
        if product and not product._pan_sales_taxes(company):
            if product._pan_older_than_sales_taxes(company):
                company._pan_tax_labour()
                _logger.info(
                    "%s has the default sales tax of %s now",
                    product.display_name,
                    company.name,
                )
            else:
                _logger.info(
                    "%s has no sales tax in %s: it had one, so somebody took it off",
                    product.display_name,
                    company.name,
                )
        _name_the_invoices(env, company, product)


def _name_the_invoices(env, company, product):
    lines = env["account.move.line"].search(
        [
            ("company_id", "=", company.id),
            ("move_id.move_type", "=", "out_invoice"),
            ("move_id.state", "in", ("draft", "posted")),
            ("move_id.payment_state", "!=", "reversed"),
            ("display_type", "=", "product"),
            ("tax_ids", "=", False),
            ("price_subtotal", "!=", 0),
            "|",
            ("product_id", "in", product.ids),
            ("pan_fsm_material_id", "!=", False),
        ]
    )
    # A tax that somebody took off, or a customer who pays none, is meant.
    invoices = lines.filtered(
        lambda line: (
            line.product_id._pan_older_than_sales_taxes(company)
            and line.move_id.fiscal_position_id.map_tax(company._pan_sales_tax())
        )
    ).move_id
    if not invoices:
        return
    _logger.warning(
        "Work order invoices of %s without sales tax: %s",
        company.name,
        ", ".join(f"{m.display_name} (id {m.id}, {m.state})" for m in invoices),
    )
    parts = []
    for state, label in (
        ("draft", env._("Draft")),
        ("posted", env._("Posted")),
    ):
        links = [m._get_html_link() for m in invoices if m.state == state]
        if links:
            parts.append(Markup("<li>%s: %s</li>") % (label, Markup(", ").join(links)))
    company.partner_id.message_post(
        body=Markup("%s<ul>%s</ul>")
        % (
            env._(
                "These work order invoices were made without sales tax. An update changed none of them: set the tax on a draft, credit a posted one and make it again."
            ),
            Markup().join(parts),
        ),
        subtype_xmlid="mail.mt_note",
    )
