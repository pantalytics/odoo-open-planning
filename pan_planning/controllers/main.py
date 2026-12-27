# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from werkzeug.exceptions import Forbidden

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from ..tools import get_times, to_local


class PlanningController(http.Controller):
    def _get_link(self, token):
        """The link, in the language and the company of who it is about. A wrong, ended or withdrawn one is simply not
        there."""
        link = request.env["pan.planning.link"]._get_by_token(token)
        if not link:
            raise request.not_found()
        # The words of the page itself too.
        request.update_context(lang=link.resource_id._pan_get_lang(link.company_id))
        return link.with_context(lang=request.env.lang).with_company(link.company_id)

    def _is_own(self, link):
        """Whether who looks can act as the person of the link. A planner who tries a link while logged in cannot:
        nobody does anything in the name of somebody else."""
        user = request.env.user
        return not user._is_internal() or user == link.resource_id.user_id

    def _back(self, link, is_done, text=None):
        """To the page, with the answer. Reading the page again does not send the form again."""
        if text:
            request.session["pan_planning_answer"] = [is_done, text]
        return self._private(request.redirect(link._get_path(), 303))

    def _private(self, response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @http.route(
        "/planning/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def schedule(self, token, **kwargs):
        """The schedule behind a link. It changes nothing: a mail scanner opens it too."""
        link = self._get_link(token)
        person, company, lang = link.resource_id, link.company_id, link.env.lang
        tz = person.tz or "UTC"
        is_own = self._is_own(link)
        shifts, can_act = link._get_shifts(), is_own and company.pan_planning_link_act
        offered = link._get_offered() if can_act else shifts.browse()
        can = (shifts | offered)._get_can(person) if can_act else {}
        get_details = shifts.env["pan.planning.shift"]._get_mail_details

        def show(shift):
            return {
                "id": shift.id,
                "times": get_times(shift.env, shift.start, shift.stop, tz, lang),
                "week": to_local(shift.start, tz).isocalendar().week,
                "role": ", ".join(get_details(shift)),
                "note": shift.note,
                "of": shift in offered and shift.resource_id.name,
                "swap": shift.swap_requested and shift.resource_id == person,
                **can.get(shift, {}),
            }

        has_feed = is_own and company.pan_planning_feed
        feeds = link.env["pan.planning.feed"]
        return self._private(
            request.render(
                "pan_planning.schedule_page",
                {
                    "html_data": {"lang": lang.replace("_", "-")},
                    "name": person.name,
                    "company": company,
                    "tz": tz,
                    "path": link._get_path(),
                    "csrf": request.csrf_token(),
                    "answer": request.session.pop("pan_planning_answer", None),
                    "shifts": [show(shift) for shift in shifts],
                    "offered": [show(shift) for shift in offered],
                    "has_feed": has_feed,
                    "feed": has_feed and feeds._get_of(person, company),
                    "feed_open": "calendar" in kwargs,
                },
            )
        )

    @http.route(
        "/planning/<string:token>/<any(take,swap,keep,give_back):what>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
    )
    def act(self, token, what, shift="", **kwargs):
        link = self._get_link(token)
        if not link.company_id.pan_planning_link_act or not self._is_own(link):
            raise Forbidden()
        done = {
            "take": link.env._("This shift is yours now."),
            "swap": link.env._("Your colleagues can take this shift now."),
            "keep": link.env._("You keep this shift."),
            "give_back": link.env._("You gave back this shift."),
        }[what]
        try:
            with request.env.cr.savepoint():
                link._act(what, shift)
        except UserError as error:
            return self._back(link, False, str(error))
        return self._back(link, True, done)

    @http.route(
        "/planning/<string:token>/calendar/<any(add,renew,withdraw):what>",
        type="http",
        auth="public",
        methods=["POST"],
        sitemap=False,
    )
    def change_feed(self, token, what, **kwargs):
        link = self._get_link(token)
        if not link.company_id.pan_planning_feed or not self._is_own(link):
            raise Forbidden()
        feeds, who = link.env["pan.planning.feed"], (link.resource_id, link.company_id)
        if what == "withdraw":
            feeds._get_of(*who).unlink()
            return self._back(link, True, link.env._("The address is withdrawn."))
        feeds._get_or_make(*who, renew=what == "renew")
        response = self._back(
            link, True, what == "renew" and link.env._("This is the new address.")
        )
        response.headers["Location"] += "?calendar=1"
        return response

    @http.route(
        "/planning/calendar/<string:token>.ics",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
        readonly=True,
        save_session=False,
    )
    def calendar(self, token, **kwargs):
        """What a calendar app reads, again and again. With the tag of last time it gets the whole only if it changed."""
        feed = request.env["pan.planning.feed"]._get_by_token(token)
        if not feed:
            raise request.not_found()
        text, etag = feed._get_calendar()
        response = request.make_response(
            text.encode(),
            [
                ("Content-Type", "text/calendar; charset=utf-8"),
                ("Content-Disposition", 'inline; filename="schedule.ics"'),
                ("X-Content-Type-Options", "nosniff"),
            ],
        )
        self._private(response)
        response.headers["Cache-Control"] = "private, no-cache"
        response.set_etag(etag)
        return response.make_conditional(request.httprequest)
