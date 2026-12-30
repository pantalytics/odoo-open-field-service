# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Which language a reader gets. A mail, a report and an invoice are the customer's, a
message to a technician is the technician's. What is noted for the office is in the
language of who did it."""


def reads(env, partner, company=None):
    """The language of this contact, or that of the company that asks."""
    company = company or env.company
    for lang in (partner.sudo().lang, company.sudo().partner_id.lang, env.lang):
        if lang and (code := env["res.lang"]._get_code(lang)):
            return code
    return "en_US"
