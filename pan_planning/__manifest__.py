# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning",
    "summary": "Who works when: shifts on a timeline, repeats, open shifts, publishing by mail, own schedule on a phone",
    "version": "19.0.1.4.0",
    "category": "Human Resources/Planning",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "description": """
<h3>Open source and community</h3>
<p>Open Planning is open source (LGPL-3). Discuss, report issues and contribute on GitHub:</p>
<ul>
<li><a href="https://github.com/pantalytics/odoo-open-planning" target="_blank">Repository</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-planning/issues" target="_blank">Issues</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-planning/discussions" target="_blank">Discussions</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-planning/pulls" target="_blank">Pull requests</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-planning/blob/main/CONTRIBUTING.md" target="_blank">CONTRIBUTING.md</a></li>
</ul>
""",
    "license": "LGPL-3",
    "depends": ["hr", "mail", "pan_web_gantt", "pan_web_gantt_resource", "resource"],
    "data": [
        "security/planning_groups.xml",
        "security/ir.model.access.csv",
        "security/planning_rules.xml",
        "data/ir_cron.xml",
        "data/mail_templates.xml",
        "wizard/publish_views.xml",
        "views/shift_views.xml",
        "views/shift_employee_views.xml",
        "views/role_views.xml",
        "views/template_views.xml",
        "views/resource_views.xml",
        "views/hr_employee_views.xml",
        "views/sending_views.xml",
        "views/link_views.xml",
        "views/feed_views.xml",
        "views/schedule_page.xml",
        "views/res_config_settings_views.xml",
        "report/hours_report_views.xml",
        "report/week_report_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pan_planning/static/src/**/*",
            ("remove", "pan_planning/static/src/shift_gantt.js"),
        ],
        # With the timeline it is made of.
        "web.assets_backend_lazy": ["pan_planning/static/src/shift_gantt.js"],
        "web.assets_unit_tests": ["pan_planning/static/tests/**/*"],
    },
    "demo": ["data/demo.xml"],
    "application": True,
    "installable": True,
}
