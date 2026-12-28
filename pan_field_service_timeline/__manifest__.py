# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Field Service Pro: Timeline",
    "summary": "All technicians next to each other on a timeline, to plan work orders by dragging",
    "version": "19.0.1.0.0",
    "category": "Services/Field Service",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-field-service",
    "license": "LGPL-3",
    "depends": [
        "pan_field_service",
        "pan_web_gantt",
        "pan_web_gantt_resource",
    ],
    "data": [
        "views/fsm_order_views.xml",
        "views/actions.xml",
    ],
    "assets": {
        # With the Gantt view it extends, which is only loaded when it opens.
        "web.assets_backend_lazy": [
            "pan_field_service_timeline/static/src/**/*",
        ],
        "web.assets_unit_tests": [
            "pan_field_service_timeline/static/tests/**/*",
        ],
    },
    "installable": True,
    # With the Gantt view there it comes, and brings the working hours along.
    "auto_install": ["pan_field_service", "pan_web_gantt"],
}
