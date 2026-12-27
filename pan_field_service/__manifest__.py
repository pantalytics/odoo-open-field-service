# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro",
    "summary": "Work orders at the customer, with time, photos, signature and invoice",
    "version": "19.0.1.8.5",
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
        "wizard/fsm_order_sign_wizard_views.xml",
        "wizard/pan_fsm_finish_views.xml",
        "wizard/pan_fsm_no_tax_views.xml",
        "views/fsm_order_views.xml",
        "views/fsm_order_invoice_views.xml",
        "views/res_partner_views.xml",
        "views/fsm_person_views.xml",
        "views/menus.xml",
        "data/pan_map_data.xml",
        "views/fsm_order_map_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pan_field_service/static/src/**/*",
            ("remove", "pan_field_service/static/src/map/**/*"),
        ],
        "web.assets_backend_lazy": ["pan_field_service/static/src/map/**/*"],
    },
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
