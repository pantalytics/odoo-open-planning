# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Projects",
    "summary": "Shifts on a project and a task, and planned hours next to the hours that were worked",
    "version": "19.0.1.2.0",
    "category": "Human Resources/Planning",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["pan_planning", "hr_timesheet"],
    "data": [
        "security/ir.model.access.csv",
        "security/template_rules.xml",
        "security/worked_report_rules.xml",
        "report/worked_report_views.xml",
        "views/shift_views.xml",
        "views/template_views.xml",
        "views/schedule_views.xml",
        "views/project_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
