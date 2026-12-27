# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro: Worksheets",
    "summary": "Your own questions per kind of work, filled in on the phone and on the report",
    "version": "19.0.1.0.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "license": "LGPL-3",
    "depends": [
        "pan_field_service",
    ],
    "data": [
        "security/pan_field_service_worksheet_security.xml",
        "security/ir.model.access.csv",
        "report/worksheet_report.xml",
        "report/work_order_report.xml",
        "wizard/pan_fsm_worksheet_add_views.xml",
        "views/pan_fsm_worksheet_template_views.xml",
        "views/pan_fsm_worksheet_views.xml",
        "views/fsm_order_type_views.xml",
        "views/fsm_order_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["pan_field_service_worksheet/static/src/**/*"],
    },
    "uninstall_hook": "uninstall_hook",
    # Part of Open Field Service: comes with it.
    "auto_install": True,
    "installable": True,
}
