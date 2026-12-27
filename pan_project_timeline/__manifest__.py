# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Project Timeline",
    "summary": "Projects on a timeline, and tasks with a planned start per person and per project",
    "version": "19.0.1.2.0",
    "category": "Services/Project",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["project", "pan_web_gantt_resource"],
    "data": [
        "views/project_project_views.xml",
        "views/project_task_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pan_project_timeline/static/src/project_task_calendar.js",
        ],
        # With the timeline itself, which Odoo loads when a view asks for it.
        "web.assets_backend_lazy": [
            "pan_project_timeline/static/src/project_gantt.js",
        ],
        "web.assets_unit_tests": [
            "pan_project_timeline/static/tests/**/*",
        ],
    },
    "auto_install": True,
    "installable": True,
}
