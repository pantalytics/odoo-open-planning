# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain


class ProjectProject(models.Model):
    """Projects on a timeline, from their start to their end date."""

    _inherit = "project.project"

    pan_progress = fields.Float(
        "Progress",
        compute="_compute_pan_progress",
        export_string_translation=False,
    )
    pan_is_late = fields.Boolean(
        compute="_compute_pan_progress", export_string_translation=False
    )

    @api.depends("date", "last_update_status", "tasks.state", "stage_id.fold")
    def _compute_pan_progress(self):
        """How many tasks are done, as on Odoo's own card. Late is a project after its end date, unless it is Complete,
        in a stage that is folded, or all its tasks are done."""
        today = fields.Date.context_today(self)
        for project in self:
            done = project.task_completion_percentage
            project.pan_progress = 100 * done
            project.pan_is_late = bool(
                project.date
                and project.date < today
                and done < 1
                and project.last_update_status != "done"
                # Stages are for who works with them.
                and not project.sudo().stage_id.fold
            )

    # ---------------------------------------------------------------------------------------------- timeline

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """Also who has only projects without dates, which are there to plan."""
        if field_name != "user_id" or not self.env.user._is_internal():
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        groups = self._read_group(domain, ["user_id"])
        users = self.env["res.users"].union(*(user for (user,) in groups))
        rows = [
            {"id": user.id, "name": user.name}
            for user in users.sudo().sorted(lambda user: (user.name or "").lower())
        ]
        return [{"id": False, "name": self.env._("Unassigned")}, *rows]

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name == "user_id":
            for user in values:
                info[user.id] = {
                    **info.get(user.id, {}),
                    "image": f"/web/image/res.users/{user.id}/avatar_128",
                }
        return info

    @api.model
    def _pan_gantt_marks(self, group_by, domain, start, stop):
        """The milestones of the projects on the screen, each on the row of its project. With rows in rows the same
        value is there more than once, and nobody can tell which one it is about."""
        marks = super()._pan_gantt_marks(group_by, domain, start, stop)
        if not self.env.user._is_internal() or len(group_by) != 1:
            return marks
        (name,) = group_by
        shown = (
            Domain(domain)
            & Domain("date_start", "<=", self._pan_to_day(stop - timedelta(seconds=1)))
            & Domain("date", ">=", self._pan_to_day(start))
        )
        for project, mark in self._pan_get_marks(shown, start, stop):
            value = project[name]
            if isinstance(value, models.BaseModel):
                rows = value.ids or [False]
            else:
                rows = [value]
            mark["name"] = f"{project.display_name}: {mark['name']}"
            marks += [mark | {"row": row} for row in rows]
        return marks

    @api.model
    def _pan_to_day(self, moment):
        """The day somebody reads on their clock."""
        return fields.Datetime.context_timestamp(self, moment).date()

    @api.model
    def _pan_get_marks(self, domain, start, stop, deadlines=False):
        """The days that matter in these projects, as pairs of the project and a mark: its milestones, when it works
        with them, and with ``deadlines`` its own end date."""
        first, last = (
            self._pan_to_day(day) for day in (start, stop - timedelta(seconds=1))
        )
        found = []
        Milestone = self.env["project.milestone"]
        if Milestone.has_access("read"):
            milestones = Milestone.search(
                Domain(
                    "project_id", "any", domain & Domain("allow_milestones", "=", True)
                )
                & Domain("deadline", ">=", first)
                & Domain("deadline", "<=", last),
                order="deadline, id",
            )
            found += [
                (
                    milestone.project_id,
                    {
                        "at": fields.Date.to_string(milestone.deadline),
                        "name": milestone.name,
                        "danger": milestone.is_deadline_exceeded,
                        "done": milestone.is_reached,
                    },
                )
                for milestone in milestones
            ]
        if deadlines:
            projects = self.search(
                domain & Domain("date", ">=", first) & Domain("date", "<=", last),
                order="date, id",
            )
            found += [
                (
                    project,
                    {
                        "at": fields.Date.to_string(project.date),
                        "name": self.env._("Project Deadline"),
                        "danger": project.pan_is_late,
                        "done": project.last_update_status == "done",
                    },
                )
                for project in projects
            ]
        return found
