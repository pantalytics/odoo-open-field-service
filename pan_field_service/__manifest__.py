# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro",
    "summary": "Work orders at the customer, with time, photos, signature and invoice",
    "version": "19.0.1.9.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "description": """
<h3>Open source and community</h3>
<p>Open Field Service is open source (LGPL-3). Discuss, report issues and contribute on GitHub:</p>
<ul>
<li><a href="https://github.com/pantalytics/odoo-open-field-service" target="_blank">Repository</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-field-service/issues" target="_blank">Issues</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-field-service/discussions" target="_blank">Discussions</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-field-service/pulls" target="_blank">Pull requests</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-field-service/blob/19.0/CONTRIBUTING.md" target="_blank">CONTRIBUTING.md</a></li>
</ul>
""",
    "license": "LGPL-3",
    "depends": [
        "fieldservice",
        "fieldservice_account",
    ],
    "data": [
        "security/pan_field_service_security.xml",
        "security/pan_fsm_repeat_security.xml",
        "security/ir.model.access.csv",
        "data/pan_field_service_data.xml",
        "data/mail_template_data.xml",
        "data/pan_fsm_repeat_data.xml",
        "report/work_order_report.xml",
        "wizard/fsm_order_sign_wizard_views.xml",
        "wizard/pan_fsm_finish_views.xml",
        "wizard/pan_fsm_finish_customer_views.xml",
        "wizard/pan_fsm_no_tax_views.xml",
        "wizard/pan_fsm_repeat_stop_views.xml",
        "views/fsm_order_views.xml",
        "views/fsm_order_customer_views.xml",
        "views/fsm_order_invoice_views.xml",
        "views/fsm_order_material_views.xml",
        "views/fsm_order_sale_views.xml",
        "views/pan_fsm_report_views.xml",
        "views/res_partner_views.xml",
        "views/fsm_person_views.xml",
        "views/menus.xml",
        "views/res_config_settings_views.xml",
        "views/portal_templates.xml",
        "views/pan_fsm_repeat_views.xml",
        "data/pan_map_data.xml",
        "views/fsm_order_map_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pan_field_service/static/src/**/*",
            ("remove", "pan_field_service/static/src/portal/**/*"),
            ("remove", "pan_field_service/static/src/map/**/*"),
        ],
        "web.assets_backend_lazy": ["pan_field_service/static/src/map/**/*"],
        "web.assets_frontend": ["pan_field_service/static/src/portal/**/*"],
    },
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
