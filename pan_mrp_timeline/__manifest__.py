# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Manufacturing Timeline",
    "summary": "A timeline of work orders per work center and of manufacturing orders per product",
    "version": "19.0.1.0.2",
    "category": "Supply Chain/Manufacturing",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["mrp", "pan_web_gantt_resource"],
    "data": [
        "views/mrp_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
