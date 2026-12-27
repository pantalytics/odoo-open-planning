# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Sales",
    "summary": "Plan the services that were sold: what is still to be planned, and planned hours on the order",
    "version": "19.0.1.2.0",
    "category": "Human Resources/Planning",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["pan_planning", "sale"],
    "data": [
        "views/product_views.xml",
        "views/role_views.xml",
        "views/shift_views.xml",
        "views/sale_order_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
