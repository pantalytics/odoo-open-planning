# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.http import request

from ..tools import get_times, to_local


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
        lang = link.resource_id._pan_get_lang(link.company_id)
        # The words of the page itself too.
        request.update_context(lang=lang)
        tz = link.resource_id.tz or "UTC"
        shifts = link.with_context(lang=lang)._get_shifts()
        details = shifts.env["pan.planning.shift"]._get_mail_details
        response = request.render(
            "pan_planning.schedule_page",
            {
                "html_data": {"lang": lang.replace("_", "-")},
                "name": link.resource_id.name,
                "company": link.company_id,
                "tz": tz,
                "shifts": [
                    {
                        "times": get_times(
                            shift.env, shift.start, shift.stop, tz, lang
                        ),
                        "week": to_local(shift.start, tz).isocalendar().week,
                        "role": ", ".join(details(shift)),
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
