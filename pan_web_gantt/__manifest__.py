# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Gantt View",
    "summary": "A timeline for any model: rows by group, drag, resize and make by dragging, capacity per row, touch and keyboard",
    "description": "A Gantt view type for other modules. See README.md in the module.",
    "version": "19.0.1.2.0",
    "category": "Hidden",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["web"],
    "assets": {
        "web.assets_backend_lazy": [
            "pan_web_gantt/static/src/**/*",
        ],
        "web.assets_unit_tests": [
            "pan_web_gantt/static/tests/**/*",
        ],
    },
    "installable": True,
}
