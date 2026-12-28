# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro: Offline",
    "summary": "A technician does a whole job without a network, and it is sent when it is back",
    "version": "19.0.1.0.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "license": "LGPL-3",
    "depends": [
        "pan_field_service",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/today_templates.xml",
    ],
    "assets": {
        # The button on My work today, and what takes the work along from there.
        "web.assets_backend": [
            "pan_field_service_offline/static/src/shared/*",
            "pan_field_service_offline/static/src/my_work/*",
        ],
        # The page itself: OWL and Bootstrap of Odoo, nothing else of the web client.
        "pan_field_service_offline.assets_today": [
            ("include", "web._assets_helpers"),
            ("include", "web._assets_backend_helpers"),
            "web/static/src/scss/pre_variables.scss",
            "web/static/lib/bootstrap/scss/_variables.scss",
            "web/static/lib/bootstrap/scss/_variables-dark.scss",
            "web/static/lib/bootstrap/scss/_maps.scss",
            ("include", "web._assets_bootstrap_backend"),
            "web/static/src/libs/fontawesome/css/font-awesome.css",
            "web/static/src/module_loader.js",
            "web/static/lib/owl/owl.js",
            "web/static/lib/owl/odoo_module.js",
            "web/static/lib/signature_pad/signature_pad.umd.js",
            "web/static/src/core/template_inheritance.js",
            "web/static/src/core/templates.js",
            "pan_field_service/static/src/shared/*",
            "pan_field_service_offline/static/src/shared/*",
            "pan_field_service_offline/static/src/app/*",
        ],
    },
    # Part of Open Field Service: comes with it.
    "auto_install": True,
    "installable": True,
}
