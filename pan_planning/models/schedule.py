# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import SQL

from ..tools import PLANNER, get_times


class PlanningSchedule(models.Model):
    """The schedule as employees know it: every shift as it was last sent, a deleted one too, until the planner
    publishes. They read nothing else, so that a draft or a change is never seen before it is sent.

    What an employee does with a shift is here too. They have no right to write one: each of these checks who asks, and
    only ever acts for that person.
    """

    _name = "pan.planning.schedule"
    _description = "Schedule"
    _inherit = ["pan.planning.timeline"]
    _order = "start, id"
    _auto = False
    _depends = {
        "pan.planning.shift": [
            "allocated_hours",
            "company_id",
            "note",
            "properties",
            "resource_id",
            "role_id",
            "sent_company_id",
            "sent_hours",
            "sent_note",
            "sent_properties",
            "sent_resource_id",
            "sent_role_id",
            "sent_start",
            "sent_stop",
            "start",
            "state",
            "stop",
            "swap_requested",
            "to_resend",
            "user_id",
        ],
        "pan.planning.cancelled": [
            "allocated_hours",
            "company_id",
            "note",
            "properties",
            "resource_id",
            "role_id",
            "shift_number",
            "start",
            "stop",
        ],
        "resource.resource": ["user_id"],
    }

    # Behind it is the shift as it is now, which is not for employees.
    shift_id = fields.Many2one("pan.planning.shift", readonly=True, groups=PLANNER)
    # The same for a shift that was deleted.
    shift_number = fields.Integer(readonly=True, groups=PLANNER)
    resource_id = fields.Many2one("resource.resource", "Resource", readonly=True)
    user_id = fields.Many2one("res.users", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    role_id = fields.Many2one(
        "pan.planning.role",
        "Role",
        readonly=True,
        group_expand="_group_expand_role_id",
    )
    color = fields.Integer(related="role_id.color")
    start = fields.Datetime("From", readonly=True)
    stop = fields.Datetime("To", readonly=True)
    allocated_hours = fields.Float("Hours", readonly=True)
    note = fields.Text("Note", readonly=True)
    properties = fields.Properties(
        "Properties", definition="role_id.shift_properties_definition", readonly=True
    )
    swap_requested = fields.Boolean("Swap Asked", readonly=True)
    times = fields.Char("When", compute="_compute_times")
    is_mine = fields.Boolean(compute="_compute_employee_can")
    can_take = fields.Boolean(compute="_compute_employee_can")
    can_swap = fields.Boolean(compute="_compute_employee_can")
    can_give_back = fields.Boolean(compute="_compute_employee_can")

    @property
    def _table_query(self):
        """Shifts as they are, shifts as they were sent, and deleted ones; ids of the first two are even."""
        shift = self.env["pan.planning.shift"]
        told = shift._get_told_fields()
        sent = SQL(", ").join(
            SQL("%s AS %s", SQL.identifier("shift", column), SQL.identifier(name))
            for name, column in told.items()
        )
        return SQL(
            """
            SELECT shift.id * 2 AS id, shift.id AS shift_id, shift.id AS shift_number, shift.user_id, shift.swap_requested, %(names)s
              FROM pan_planning_shift shift
             WHERE %(is_live)s
         UNION ALL
            SELECT shift.id * 2, shift.id, shift.id, resource.user_id, shift.swap_requested, %(sent)s
              FROM pan_planning_shift shift
         LEFT JOIN resource_resource resource ON resource.id = shift.sent_resource_id
             WHERE shift.sent_start IS NOT NULL AND NOT %(is_live)s
         UNION ALL
            SELECT gone.id * 2 + 1, NULL, gone.shift_number, resource.user_id, FALSE, %(gone)s
              FROM pan_planning_cancelled gone
              JOIN resource_resource resource ON resource.id = gone.resource_id
            """,
            names=SQL(", ").join(SQL.identifier("shift", name) for name in told),
            sent=sent,
            gone=SQL(", ").join(SQL.identifier("gone", name) for name in told),
            is_live=shift._sql_is_live(),
        )

    @api.depends_context("tz", "lang")
    @api.depends("start", "stop")
    def _compute_times(self):
        tz = self.env.context.get("tz") or self.env.user.tz or "UTC"
        for row in self:
            row.times = get_times(self.env, row.start, row.stop, tz)

    @api.depends("resource_id", "role_id")
    def _compute_display_name(self):
        for row in self:
            names = [
                row.resource_id.name or self.env._("Open Shift"),
                row.role_id.name,
            ]
            row.display_name = ", ".join(filter(None, names))

    @api.depends_context("uid")
    @api.depends("start", "resource_id", "role_id", "swap_requested", "company_id")
    def _compute_employee_can(self):
        for company, rows in self.grouped("company_id").items():
            can = rows._get_can(self._get_my_resource(company))
            for row in rows:
                row.is_mine = row.user_id == self.env.user
                for name in ("can_take", "can_swap", "can_give_back"):
                    row[name] = can[row][name]

    def _get_can(self, me):
        """What ``me``, a resource or nobody, can do with each row: ``{row: {"can_take": True, ...}}``.

        What the planner is changing right now can wait until it is published.
        """
        now = fields.Datetime.now()
        can = {}
        for row in self:
            company, shift = row.company_id.sudo(), row.sudo().shift_id
            # Somebody of no company can work for more than one.
            is_ours = bool(me) and me.company_id.id in (False, company.id)
            is_mine = is_ours and row.resource_id == me
            is_coming = (
                shift.state == "published" and not shift.to_resend and row.start > now
            )
            is_free = not row.resource_id or row.swap_requested
            in_time = is_coming and row.start - now >= timedelta(
                days=max(company.pan_planning_change_days, 0)
            )
            can[row] = {
                "can_take": bool(
                    is_ours
                    and is_coming
                    and is_free
                    and not is_mine
                    and shift._fits(me)
                ),
                "can_swap": bool(
                    is_mine and in_time and company.pan_planning_change == "swap"
                ),
                "can_give_back": bool(
                    is_mine and in_time and company.pan_planning_change == "give_back"
                ),
                "can_keep": bool(
                    is_mine and shift.swap_requested and shift.resource_id == me
                ),
            }
        return can

    @api.model
    def _get_my_resource(self, company):
        """The resource of the user in a company."""
        resources = (
            self.env["resource.resource"]
            .sudo()
            .search(
                [
                    ("user_id", "=", self.env.uid),
                    ("resource_type", "=", "user"),
                    ("company_id", "=", company.id),
                ]
            )
        )
        return resources.filtered("employee_id")[:1] or resources[:1]

    def _get_me(self):
        """Who asks, by their login; they have to see the shift."""
        self.ensure_one()
        if not self.env.user._is_internal():
            raise AccessError(self.env._("Only employees have shifts."))
        if not self.exists() or not self.has_access("read"):
            # Often one a colleague took a moment ago: say that, in words for people.
            raise AccessError(self.env._("This shift is not free any more."))
        return self._get_my_resource(self.company_id)

    def _get_words(self, tz=None):
        """The shift in one line. It takes all rights: call it only for who sees the shift."""
        row = self.sudo()
        tz = tz or self.env.context.get("tz") or self.env.user.tz or "UTC"
        details = self.env["pan.planning.shift"].sudo()._get_mail_details(row)
        return ", ".join([get_times(self.env, row.start, row.stop, tz), *details])

    @api.model
    def _get_done(self):
        """What somebody reads when it went well, with a login and with a link."""
        return {
            "take": self.env._("This shift is yours now."),
            "swap": self.env._("Your colleagues can take this shift now."),
            "keep": self.env._("You keep this shift."),
            "give_back": self.env._("You gave back this shift."),
        }

    def _act_and_tell(self, what, act):
        """Say which shift it was, as it can be gone from the screen, and let no second tap hit the next one."""
        me = self._get_me()
        words = self._get_words()
        act(me)
        return {
            "type": "ir.actions.client",
            "tag": "pan_planning.shift_done",
            "params": {"title": self._get_done()[what], "message": words},
        }

    def action_take(self):
        """Take an open shift, or one a colleague wants to swap."""
        return self._act_and_tell("take", self._take)

    def action_ask_swap(self):
        return self._act_and_tell("swap", self._ask_swap)

    def action_keep(self):
        """Take back the question to swap."""
        return self._act_and_tell("keep", self._keep)

    def action_give_back(self):
        return self._act_and_tell("give_back", self._give_back)

    # The same for who comes with a link instead of a login. It is up to the caller that ``me`` is who asks.

    def _claim_mine(self, me, name, refusal):
        """Lock the shift and look again, as somebody else may have been first.

        :return: the shift, with all rights
        """
        self.ensure_one()
        shift = self.sudo().shift_id
        shift._claim()
        self.invalidate_recordset()
        if not shift or not self.exists() or not self._get_can(me)[self][name]:
            raise UserError(refusal)
        return shift

    def _take(self, me):
        shift = self._claim_mine(
            me, "can_take", self.env._("This shift is not free any more.")
        )
        # Two shifts taken in two tabs at once: the second one waits here, and sees the first.
        self.env.cr.execute(
            "UPDATE resource_resource SET id = id WHERE id = %s", [me.id]
        )
        others = shift.search(
            [
                ("resource_id", "=", me.id),
                ("start", "<", shift.stop),
                ("stop", ">", shift.start),
            ]
        )
        if (
            sum(others.mapped("allocated_percentage")) + shift.allocated_percentage
            > 100
        ):
            raise UserError(self.env._("You already have a shift then."))
        if me._pan_get_leaves(shift.start, shift.stop)[me.id]:
            raise UserError(self.env._("You are off then."))
        giver = shift.resource_id
        shift._write_shifts(
            {
                "resource_id": me.id,
                "role_id": shift.role_id.id,
                "swap_requested": False,
                # Who takes a shift knows about it; there is nothing to send.
                "to_resend": False,
            }
        )
        if giver:
            shift._mail_taken(giver, me)
        shift._tell_planner("take", me)
        return True

    def _ask_swap(self, me):
        shift = self._claim_mine(
            me, "can_swap", self.env._("You cannot swap this shift any more.")
        )
        shift._write_shifts({"swap_requested": True, "to_resend": False})
        shift._tell_planner("swap", me)
        return True

    def _keep(self, me):
        shift = self._claim_mine(
            me, "can_keep", self.env._("This shift is not yours any more.")
        )
        shift._write_shifts({"swap_requested": False})
        return True

    def _give_back(self, me):
        shift = self._claim_mine(
            me, "can_give_back", self.env._("You cannot give back this shift any more.")
        )
        shift._write_shifts(
            {"resource_id": False, "role_id": shift.role_id.id, "to_resend": False}
        )
        shift._tell_planner("give_back", me)
        return True

    # The button for the calendar app.

    def action_add_to_calendar(self):
        """The private address for a calendar app, of who asks, in the first active company they work for and that
        has the feed on."""
        user, companies = self.env.user, self.env.companies
        if not user._is_internal():
            raise AccessError(self.env._("Only employees have shifts."))
        mine = companies.filtered(self._get_my_resource)
        if not mine:
            names = ", ".join(companies.mapped("display_name"))
            raise UserError(self.env._("You are not an employee of %s.", names))
        company = (mine.filtered("pan_planning_feed") or mine)[0]
        me = self._get_my_resource(company)
        feed = self.env["pan.planning.feed"]._get_or_make(me, company, user)
        return feed.sudo(False)._open()

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return (*key, any(self.env.companies.mapped("pan_planning_feed")))

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if not any(self.env.companies.mapped("pan_planning_feed")):
            for button in arch.xpath("//button[@name='action_add_to_calendar']"):
                button.getparent().remove(button)
        return arch, view
