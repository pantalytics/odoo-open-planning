# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Time Off Timeline",
    "summary": "A timeline of who is away, per department",
    "version": "19.0.1.0.0",
    "category": "Human Resources/Time Off",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["hr_holidays", "pan_web_gantt_resource"],
    "data": [
        "views/hr_leave_report_calendar_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
