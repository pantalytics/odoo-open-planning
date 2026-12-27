# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Attendances",
    "summary": "Planned hours next to the hours people were there, per person, week and day",
    "version": "19.0.1.0.0",
    "category": "Human Resources/Planning",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["pan_planning", "hr_attendance"],
    "data": [
        "security/ir.model.access.csv",
        "security/attended_report_rules.xml",
        "report/attended_report_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
