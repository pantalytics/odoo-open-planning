# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class PlanningLink(models.Model):
    """The schedule of one person, as it was sent, for who has the link. Where the company allows it they can do there
    what an employee with a login does on My Schedule."""

    _name = "pan.planning.link"
    _inherit = ["pan.planning.token"]
    _description = "Schedule Link"
    _order = "date_end desc, id desc"

    date_end = fields.Date(
        "Ends On",
        required=True,
        default=lambda self: (
            fields.Date.context_today(self)
            + timedelta(days=self.env.company.pan_planning_link_days)
        ),
    )
    active = fields.Boolean(default=True)
    state = fields.Selection(
        [("open", "Open"), ("ended", "Ended")], compute="_compute_state"
    )

    @api.depends(
        "date_end", "active", "company_id.pan_planning_links", "resource_id.active"
    )
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for link in self:
            is_open = link.active and link.date_end and link.date_end >= today
            is_open = (
                is_open
                and link.company_id.pan_planning_links
                and link.resource_id.active
            )
            link.state = "open" if is_open else "ended"

    @api.model_create_multi
    def create(self, vals_list):
        links = super().create(vals_list)
        if not all(links.company_id.mapped("pan_planning_links")):
            raise UserError(self.env._("Schedule links are off in the settings."))
        return links

    def write(self, vals):
        if vals.get("active") is False:
            self._end_feeds()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_end_feeds(self):
        self._end_feeds()

    def _end_feeds(self):
        """Who had a link that is withdrawn may have made a calendar address with it, or read the one there was.
        A link that ended by itself, or was withdrawn before, says nothing any more: call this before the change."""
        feeds = self.env["pan.planning.feed"].sudo()
        today = fields.Date.context_today(self)
        for link in self.filtered(lambda link: link.active and link.date_end >= today):
            feeds |= feeds._get_of(link.resource_id, link.company_id)
        feeds.unlink()

    def action_withdraw(self):
        self.active = False

    def _get_path(self):
        return f"/planning/{self.token}"

    def _is_open(self):
        return self.state == "open"

    def _get_offered(self):
        """What this person can take: open shifts, and those a colleague wants to swap."""
        self.ensure_one()
        now = fields.Datetime.now()
        rows = self.env["pan.planning.schedule"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("start", ">", now),
                ("start", "<", now + timedelta(days=92)),
                "|",
                ("resource_id", "=", False),
                ("swap_requested", "=", True),
            ],
            order="start, id",
        )
        can = rows._get_can(self.resource_id)
        return rows.filtered(lambda row: can[row]["can_take"])

    def _act(self, what, row_id):
        """Do what the person asks on the page. The rules are those of My Schedule, in ``pan.planning.schedule``.

        :return: which shift it was, in words
        """
        self.ensure_one()
        act = {
            "take": "_take",
            "swap": "_ask_swap",
            "keep": "_keep",
            "give_back": "_give_back",
        }[what]
        rows = self._get_offered() if what == "take" else self._get_shifts()
        row = rows.filtered(lambda row: str(row.id) == row_id)
        if not row:
            raise UserError(
                self.env._("This shift is not free any more.")
                if what == "take"
                else self.env._("This shift is not yours any more.")
            )
        words = row._get_words(self.resource_id.tz)
        getattr(row, act)(self.resource_id)
        return words


class ResourceResource(models.Model):
    _inherit = "resource.resource"

    def _pan_has_login(self):
        """An account that is closed, or one of the portal, does not open My Schedule."""
        self.ensure_one()
        user = self.sudo().user_id
        return user.active and not user.share

    def _pan_get_schedule_url(self, company, last=None):
        """Where somebody finds their schedule: My Schedule, or for who has no login a link that is still open when the
        shift of ``last`` comes. The link there is serves again, so that not every mail makes one; a shift far ahead
        asks no more of it than half the days of a new link."""
        self.ensure_one()
        base_url = company.get_base_url()
        if self._pan_has_login():
            return f"{base_url}/odoo/my-schedule"
        if not company.sudo().pan_planning_links:
            return False
        links = self.env["pan.planning.link"].sudo().with_company(company)
        today = fields.Date.context_today(links)
        half = timedelta(days=links.env.company.pan_planning_link_days // 2)
        needed = min(max(last or today, today), today + half)
        mine = {"resource_id": self.id, "company_id": company.id}
        link = links.search(
            [*((name, "=", value) for name, value in mine.items())]
            + [("date_end", ">=", needed)],
            limit=1,
        )
        return (link or links.create(mine)).url
