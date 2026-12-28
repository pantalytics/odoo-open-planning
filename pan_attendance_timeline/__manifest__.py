# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Attendances Timeline",
    "summary": "A timeline of who was there when, against the working hours",
    "version": "19.0.1.0.0",
    "category": "Human Resources/Attendances",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["hr_attendance", "pan_web_gantt_resource"],
    "data": [
        "views/hr_attendance_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
