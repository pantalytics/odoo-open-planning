# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Maintenance Timeline",
    "summary": "A timeline of maintenance requests per technician, team and equipment",
    "version": "19.0.1.0.0",
    "category": "Supply Chain/Maintenance",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["maintenance", "pan_web_gantt_resource"],
    "data": [
        "views/maintenance_request_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
