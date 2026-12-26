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
            "start",
            "stop",
        ],
        "resource.resource": ["user_id"],
    }

    # Behind it is the shift as it is now, which is not for employees.
    shift_id = fields.Many2one("pan.planning.shift", readonly=True, groups=PLANNER)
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
            SELECT shift.id * 2 AS id, shift.id AS shift_id, shift.user_id, shift.swap_requested, %(names)s
              FROM pan_planning_shift shift
             WHERE %(is_live)s
         UNION ALL
            SELECT shift.id * 2, shift.id, resource.user_id, shift.swap_requested, %(sent)s
              FROM pan_planning_shift shift
         LEFT JOIN resource_resource resource ON resource.id = shift.sent_resource_id
             WHERE shift.sent_start IS NOT NULL AND NOT %(is_live)s
         UNION ALL
            SELECT gone.id * 2 + 1, NULL, resource.user_id, FALSE, %(gone)s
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
        """What the planner is changing right now can wait until it is published."""
        now = fields.Datetime.now()
        mine = {
            company: rows[0]._get_my_resource()
            for company, rows in self.grouped("company_id").items()
        }
        for row in self:
            me, company, shift = (
                mine[row.company_id],
                row.company_id.sudo(),
                row.sudo().shift_id,
            )
            row.is_mine = row.user_id == self.env.user
            is_mine = bool(me) and row.resource_id == me
            is_coming = (
                shift.state == "published" and not shift.to_resend and row.start > now
            )
            is_free = not row.resource_id or row.swap_requested
            row.can_take = bool(
                me and is_coming and is_free and not is_mine and shift._fits(me)
            )
            in_time = is_coming and row.start - now >= timedelta(
                days=max(company.pan_planning_change_days, 0)
            )
            row.can_swap = bool(
                is_mine and in_time and company.pan_planning_change == "swap"
            )
            row.can_give_back = bool(
                is_mine and in_time and company.pan_planning_change == "give_back"
            )

    def _get_my_resource(self):
        """The resource of the user in the company of the shift."""
        self.ensure_one()
        resources = (
            self.env["resource.resource"]
            .sudo()
            .search(
                [
                    ("user_id", "=", self.env.uid),
                    ("resource_type", "=", "user"),
                    ("company_id", "=", self.company_id.id),
                ]
            )
        )
        return resources.filtered("employee_id")[:1] or resources[:1]

    def _claim_mine(self, name, refusal):
        """Lock the shift and look again, as somebody else may have been first.

        :return: the shift, with all rights
        """
        self.ensure_one()
        if not self.env.user._is_internal():
            raise AccessError(self.env._("Only employees have shifts."))
        if not self.exists() or not self.has_access("read"):
            # Often one a colleague took a moment ago: say that, in words for people.
            raise AccessError(self.env._("This shift is not free any more."))
        shift = self.sudo().shift_id
        shift._claim()
        self.invalidate_recordset()
        if not shift or not self.exists() or not self[name]:
            raise UserError(refusal)
        return shift

    def action_take(self):
        """Take an open shift, or one a colleague wants to swap."""
        shift = self._claim_mine(
            "can_take", self.env._("This shift is not free any more.")
        )
        me = self._get_my_resource()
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
        shift._tell_planner("take", me.name)
        return True

    def action_ask_swap(self):
        shift = self._claim_mine(
            "can_swap", self.env._("You cannot swap this shift any more.")
        )
        shift._write_shifts({"swap_requested": True, "to_resend": False})
        shift._tell_planner("swap", shift.resource_id.name)
        return True

    def action_keep(self):
        """Take back the question to swap."""
        refusal = self.env._("This shift is not yours any more.")
        shift = self._claim_mine("is_mine", refusal)
        if not shift.swap_requested or shift.resource_id != self.resource_id:
            raise UserError(refusal)
        shift._write_shifts({"swap_requested": False})
        return True

    def action_give_back(self):
        shift = self._claim_mine(
            "can_give_back", self.env._("You cannot give back this shift any more.")
        )
        giver = shift.resource_id
        shift._write_shifts(
            {"resource_id": False, "role_id": shift.role_id.id, "to_resend": False}
        )
        shift._tell_planner("give_back", giver.name)
        return True
