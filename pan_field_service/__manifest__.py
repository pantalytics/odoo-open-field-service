# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro",
    "summary": "The technician's day on a phone: today's work orders, start and stop with the time recorded, notes and photos, the customer's signature, a report mailed to the customer, an invoice from the order",
    "version": "19.0.1.1.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "license": "LGPL-3",
    "depends": [
        "fieldservice",
        "fieldservice_account",
    ],
    "data": [
        "security/pan_field_service_security.xml",
        "security/ir.model.access.csv",
        "data/pan_field_service_data.xml",
        "report/work_order_report.xml",
        "views/fsm_order_views.xml",
        "views/menus.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
