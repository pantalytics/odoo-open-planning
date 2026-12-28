# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
import re
from urllib.parse import quote

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import hmac

# What somebody still looks back at, and as far as repeats are usually made.
DAYS_BACK, DAYS_AHEAD = 31, 366


class PlanningFeed(models.Model):
    """The address at which a calendar app reads the schedule of one person, as it was sent.

    It has no last day, as the app would go quiet without a word. It ends when the person withdraws or renews it, when
    they are archived, and when the company turns it off. One made with a login ends with that login, as My Schedule
    does. One made with a link is there for who may see the page of a link: it ends when an open link of theirs is
    withdrawn or links are turned off.
    """

    _name = "pan.planning.feed"
    _inherit = ["pan.planning.token"]
    _description = "Schedule in a Calendar App"

    user_id = fields.Many2one(
        "res.users",
        ondelete="cascade",
        readonly=True,
        help="Whose login made it; nobody when it was made on the page of a link.",
    )
    webcal_url = fields.Char(compute="_compute_app_urls")
    google_url = fields.Char(compute="_compute_app_urls")

    _one_per_person = models.UniqueIndex(
        "(resource_id, company_id, COALESCE(user_id, 0))"
    )

    @api.depends("url")
    def _compute_app_urls(self):
        """The addresses that open a calendar app, which then asks whether to subscribe."""
        for feed in self:
            webcal = re.sub(r"^https?:", "webcal:", feed.url or "")
            feed.webcal_url = webcal
            feed.google_url = (
                f"https://calendar.google.com/calendar/r?cid={quote(webcal, safe='')}"
            )

    def _get_path(self):
        return f"/planning/calendar/{self.token}.ics"

    def _is_open(self):
        self.ensure_one()
        company, person, user = self.company_id, self.resource_id, self.user_id
        if not (company.active and company.pan_planning_feed and person.active):
            return False
        if user:
            return (
                person.user_id == user
                and person._pan_has_login()
                and company in user.company_ids
            )
        # Made with a link: the same rule as the link, but without a last day.
        return company.pan_planning_links

    @api.model
    def _get_of(self, resource, company, user=None):
        return self.sudo().search(
            [
                ("resource_id", "=", resource.id),
                ("company_id", "=", company.id),
                ("user_id", "=", user.id if user else False),
            ]
        )

    @api.model
    def _get_or_make(self, resource, company, user=None, renew=False):
        """The address of a person; of two that ask at once the second waits, and gets the same one."""
        if not company.sudo().pan_planning_feed:
            raise UserError(self.env._("The calendar feed is off in the settings."))
        self.env.cr.execute(
            "UPDATE resource_resource SET id = id WHERE id = %s", [resource.id]
        )
        feed = self._get_of(resource, company, user)
        if renew:
            feed.unlink()
            feed = feed.browse()
        return feed or feed.create(
            {
                "resource_id": resource.id,
                "company_id": company.id,
                "user_id": user.id if user else False,
            }
        )

    # On the screen of who has a login. They only ever have rights on their own.

    def _open(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Add to My Calendar"),
            "res_model": self._name,
            "res_id": self.id,
            "views": [(self.env.ref("pan_planning.feed_form").id, "form")],
            "target": "new",
        }

    def _go(self, url):
        return {"type": "ir.actions.act_url", "url": url, "target": "new"}

    def action_google(self):
        self.check_access("read")
        return self._go(self.google_url)

    def action_other_app(self):
        self.check_access("read")
        return {**self._go(self.webcal_url), "target": "self"}

    def action_renew(self):
        self.ensure_one()
        self.check_access("read")
        return self._get_or_make(
            self.resource_id.sudo(), self.company_id, self.env.user, renew=True
        )._open()

    def action_withdraw(self):
        self.check_access("read")
        self.sudo().unlink()
        return {"type": "ir.actions.act_window_close"}

    # What the calendar app reads.

    def _get_calendar(self):
        """The schedule in iCalendar (RFC 5545), and a tag that is the same as long as nothing changed.

        :return: ``(text, etag)``
        """
        self.ensure_one()
        lang = self.resource_id._pan_get_lang(self.company_id)
        shifts = self.with_context(lang=lang)._get_shifts(DAYS_BACK, DAYS_AHEAD)
        env = shifts.env
        get_details = env["pan.planning.shift"]._get_mail_details
        events = []
        for shift in shifts:
            # The number of a shift is nobody's business, but has to be the same every time, also once it is deleted.
            number = hmac(env, "pan_planning.feed", shift.shift_number or -shift.id)
            swap = env._("Swap Asked") if shift.swap_requested else ""
            events.append(
                [
                    ("UID", f"{number[:40]}@pan_planning"),
                    ("DTSTART", _utc(shift.start)),
                    ("DTEND", _utc(shift.stop)),
                    (
                        "SUMMARY",
                        _text(", ".join(get_details(shift)) or env._("Shift")),
                    ),
                    (
                        "DESCRIPTION",
                        _text("\n".join(filter(None, [swap, shift.note]))),
                    ),
                ]
            )
        name = _text(env._("Schedule %s", self.company_id.name))
        etag = hashlib.sha256(repr((name, events)).encode()).hexdigest()
        # A shift that is gone from the schedule is gone from here, and what is newer wins by its DTSTAMP.
        now = _utc(fields.Datetime.now())
        lines = [
            ("BEGIN", "VCALENDAR"),
            ("VERSION", "2.0"),
            ("PRODID", "-//Pantalytics//Open Planning//EN"),
            ("METHOD", "PUBLISH"),
            ("X-WR-CALNAME", name),
            ("REFRESH-INTERVAL;VALUE=DURATION", "PT1H"),
            ("X-PUBLISHED-TTL", "PT1H"),
        ]
        for event in events:
            lines += [("BEGIN", "VEVENT"), ("DTSTAMP", now)]
            lines += [(key, value) for key, value in event if value]
            lines.append(("END", "VEVENT"))
        lines.append(("END", "VCALENDAR"))
        return "".join(_fold(f"{key}:{value}") for key, value in lines), etag


def _utc(moment):
    return moment.strftime("%Y%m%dT%H%M%SZ")


def _text(value):
    """Escaped, and without what a text may not hold."""
    value = re.sub(r"\r\n?", "\n", value or "")
    value = re.sub(r"[\x00-\x09\x0b-\x1f\x7f\x85\u2028\u2029]", " ", value)
    return re.sub(r"([\\;,])", r"\\\1", value).replace("\n", "\\n")


def _fold(line):
    """At most 75 bytes on a line, and no letter cut in two. The package vobject counts letters instead of bytes."""
    parts, size = [""], 0
    for letter in line:
        length = len(letter.encode())
        if size + length > 75:
            parts.append(" ")
            size = 1
        parts[-1] += letter
        size += length
    return "\r\n".join(parts) + "\r\n"
