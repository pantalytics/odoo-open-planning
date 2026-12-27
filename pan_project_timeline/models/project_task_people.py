# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.addons.pan_web_gantt_resource.tools import aware
from odoo.tools import format_date, format_list


class ProjectTask(models.Model):
    """The people of a task: when they are away, and how long they need."""

    _inherit = "project.task"

    pan_on_leave = fields.Char("On Leave", compute="_compute_pan_on_leave")
    pan_assignees = fields.Char(
        compute="_compute_pan_assignees",
        compute_sudo=True,
        export_string_translation=False,
    )

    @api.depends("user_ids.name")
    @api.depends_context("lang")
    def _compute_pan_assignees(self):
        """As Odoo's portal_user_names, which reads the people of every thousand tasks again."""
        names = {}
        for task in self:
            users = task.user_ids
            if users._ids not in names:
                names[users._ids] = format_list(self.env, users.mapped("name"))
            task.pan_assignees = names[users._ids]

    @api.depends("pan_planned_start", "date_deadline", "user_ids", "state")
    @api.depends_context("uid", "lang", "allowed_company_ids")
    def _compute_pan_on_leave(self):
        """Who of the task is away meanwhile and when, never why. Which absences somebody sees is up to Odoo's own
        rules: with Time Off everybody sees those of their companies, without it only their own."""
        self.pan_on_leave = False
        if not self.env.user._is_internal():
            return
        planned = self.sudo().filtered(
            lambda task: (
                task.pan_planned_start
                and task.date_deadline
                and task.user_ids
                and not task.is_closed
            )
        )
        if not planned:
            return
        absences = defaultdict(list)
        for leave in self.env["resource.calendar.leaves"].search(
            [
                ("resource_id.user_id", "in", planned.user_ids._origin.ids),
                ("time_type", "=", "leave"),
                ("date_from", "<", max(planned.mapped("date_deadline"))),
                ("date_to", ">", min(planned.mapped("pan_planned_start"))),
            ],
            order="date_from, id",
        ):
            resource = leave.sudo().resource_id
            absences[resource.user_id.id].append(
                (leave.date_from, leave.date_to, resource.tz)
            )
        if not absences:
            return
        ids = set(planned._ids)
        for task, known in zip(self, self.sudo(), strict=True):
            if known.id not in ids:
                continue
            found = []
            for user in known.user_ids:
                # Somebody who works for two companies is away from both at the same time.
                days = dict.fromkeys(
                    self._pan_format_days(*leave)
                    for leave in absences[user._origin.id]
                    if leave[0] < known.date_deadline
                    and leave[1] > known.pan_planned_start
                )
                if days:
                    name = f"{user.name}: " if len(known.user_ids) > 1 else ""
                    found.append(name + ", ".join(days))
            task.pan_on_leave = "; ".join(found)

    @api.model
    def _pan_format_days(self, start, stop, tz):
        """The first and the last day of an absence, by the clock of who is away."""
        zone = pytz.timezone(tz or "UTC")
        first, last = (
            format_date(self.env, aware(moment).astimezone(zone).date())
            for moment in (start, stop - timedelta(seconds=1))
        )
        return first if first == last else f"{first} - {last}"

    def _pan_set_end(self, vals, start):
        """Whoever drew more than a day said how long it takes, and that stays."""
        stop = fields.Datetime.to_datetime(vals.get("date_deadline"))
        if not stop or stop - start > timedelta(days=1):
            return
        users = self.sudo().user_ids
        if "user_ids" in vals:
            field = self._fields["user_ids"]
            ids = field.convert_to_cache(vals["user_ids"], self.sudo())
            users = users.browse(ids)
        end = self._pan_get_end(start, users)
        if end and end > stop:
            vals["date_deadline"] = end

    def _pan_get_end(self, start, users):
        """When a task of more than a day is done if these people start then: the end of the working day on which each
        of them has worked their part of the allocated hours, days off left out. Nothing for a task of a day or less,
        without hours, or for who has no working hours to count."""
        self.ensure_one()
        part = self.sudo().allocated_hours / (len(users) or 1)
        resources = users._pan_get_user_resources()
        if not users:
            resources = {False: users._pan_get_company_resource()}
        ends = [
            resource._pan_get_end(
                start, part, whole_day=self.env.context.get("pan_gantt_scale") != "day"
            )
            for resource in resources.values()
        ]
        return max(filter(None, ends), default=False)
