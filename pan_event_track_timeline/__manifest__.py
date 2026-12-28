# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Planning: Event Tracks Timeline",
    "summary": "A timeline of the tracks of an event, per location",
    "version": "19.0.1.0.0",
    "category": "Marketing/Events",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-planning",
    "license": "LGPL-3",
    "depends": ["website_event_track", "pan_web_gantt"],
    "data": [
        "views/event_track_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
