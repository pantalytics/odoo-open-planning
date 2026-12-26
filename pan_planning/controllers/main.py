# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.http import request

from ..tools import to_local


class PlanningController(http.Controller):
    @http.route(
        "/planning/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def schedule(self, token, **kwargs):
        """The schedule behind a link. A wrong, ended or withdrawn one is simply not there."""
        link = request.env["pan.planning.link"]._get_by_token(token)
        if not link:
            raise request.not_found()
        lang = (
            link.resource_id.user_id.lang or link.company_id.partner_id.lang or "en_US"
        )
        tz = link.resource_id.tz or "UTC"
        shifts = link.with_context(lang=lang)._get_shifts()
        response = request.render(
            "pan_planning.schedule_page",
            {
                "name": link.resource_id.name,
                "company": link.company_id,
                "tz": tz,
                "shifts": [
                    {
                        "times": shift._get_times(tz, lang),
                        "week": to_local(shift.start, tz).isocalendar().week,
                        "role": shift.role_id.name,
                        "note": shift.note,
                    }
                    for shift in shifts
                ],
            },
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response
