# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro: Helpdesk",
    "summary": "Work orders from a ticket, and the ticket on the work order",
    "version": "19.0.1.0.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "license": "LGPL-3",
    "depends": [
        "pan_field_service",
        "helpdesk_mgmt",
    ],
    "data": [
        "views/helpdesk_ticket_views.xml",
        "views/fsm_order_views.xml",
    ],
    "installable": True,
    "auto_install": True,
}
