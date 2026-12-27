# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

PEOPLE = "project.group_project_user"


class ProjectTask(models.Model):
    """A task has a time: from its planned start to its deadline."""

    _inherit = "project.task"

    def _pan_get_start_depends(self):
        # The field is there with OCA's fieldservice_project.
        if "fsm_order_ids" in self._fields:
            return ["fsm_order_ids.scheduled_date_start"]
        return []

    pan_planned_start = fields.Datetime(
        "Planned Start",
        compute="_compute_pan_planned_start",
        store=True,
        readonly=False,
        copy=False,
        tracking=True,
        index=True,
    )
    pan_has_orders = fields.Boolean(
        compute="_compute_pan_has_orders", export_string_translation=False
    )
    pan_is_late = fields.Boolean(
        compute="_compute_pan_is_late",
        compute_sudo=True,
        export_string_translation=False,
    )
    pan_blocked_by_ids = fields.Many2many(
        "project.task",
        string="Waiting For",
        compute="_compute_pan_waiting",
        compute_sudo=True,
        export_string_translation=False,
    )
    pan_conflict = fields.Char(
        "Conflict", compute="_compute_pan_waiting", compute_sudo=True
    )

    # ------------------------------------------------------------------------------------------ field service

    def _pan_get_order_start(self):
        """When the first work order of the task starts, for a task that is done by work orders."""
        self.ensure_one()
        if "fsm_order_ids" not in self._fields:
            return False
        starts = self.sudo().fsm_order_ids.mapped("scheduled_date_start")
        return min(filter(None, starts), default=False)

    @api.depends(lambda self: self._pan_get_start_depends())
    def _compute_pan_planned_start(self):
        """One task, one start: work orders are planned in Field Service, and the task follows the first of them."""
        for task in self:
            task.pan_planned_start = (
                task._pan_get_order_start() or task.pan_planned_start
            )

    @api.depends(lambda self: self._pan_get_start_depends())
    def _compute_pan_has_orders(self):
        self.pan_has_orders = False
        if "fsm_order_ids" in self._fields:
            for task in self:
                task.pan_has_orders = bool(task._pan_get_order_start())

    # ------------------------------------------------------------------------------------------------- dates

    @api.constrains("pan_planned_start", "date_deadline")
    def _check_pan_planned_start(self):
        for task in self:
            start = task.pan_planned_start
            if order_start := task._pan_get_order_start():
                if start != order_start:
                    raise ValidationError(
                        self.env._(
                            "%s starts with its first work order. Plan the work order.",
                            task.display_name,
                        )
                    )
            elif start and task.date_deadline and start > task.date_deadline:
                raise ValidationError(
                    self.env._(
                        "The planned start of %s is after its deadline.",
                        task.display_name,
                    )
                )

    @api.depends("date_deadline", "state")
    def _compute_pan_is_late(self):
        # In sudo, here and below: Odoo asks for every value of a task whether this user may read it. It adds up.
        now = fields.Datetime.now()
        for task in self:
            task.pan_is_late = bool(
                task.date_deadline and task.date_deadline < now and not task.is_closed
            )

    def write(self, vals):
        """A customer who sees no planned start can still set the deadline before it: the task has to be planned again."""
        start = self._fields["pan_planned_start"]
        if vals.get("date_deadline") and not self._has_field_access(start, "write"):
            self.check_access("write")
            self.sudo()._pan_drop_start_after(vals["date_deadline"])
        return super().write(vals)

    def plan_task_in_calendar(self, vals):
        """The calendar knows a deadline only, and offers tasks that have a start and no deadline too."""
        if vals.get("date_deadline") and "pan_planned_start" not in vals:
            self._pan_drop_start_after(vals["date_deadline"])
        return super().plan_task_in_calendar(vals)

    def _pan_drop_start_after(self, deadline):
        deadline = fields.Datetime.to_datetime(deadline)
        self.filtered(
            lambda task: (
                task.pan_planned_start
                and task.pan_planned_start > deadline
                and not task.pan_has_orders
            )
        ).pan_planned_start = False

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        # As Odoo does with the deadline.
        if self.env.context.get("convert_to_template"):
            for task, vals in zip(self, vals_list, strict=True):
                vals["pan_planned_start"] = task.pan_planned_start
        return vals_list

    # ------------------------------------------------------------------------------------------ dependencies

    @api.depends(
        "pan_planned_start",
        "state",
        "allow_task_dependencies",
        "depend_on_ids.state",
        "depend_on_ids.date_deadline",
    )
    @api.depends_context("uid", "lang")
    def _compute_pan_waiting(self):
        """What a task waits for: the open ones this user sees, and in words the ones that are not done when it starts.
        In sudo, as one by one Odoo asks of every task whether this user may read it. Who may see what is one query."""
        self.pan_blocked_by_ids = False
        self.pan_conflict = False
        depends = self._pan_get_depends()
        others = self.browse({id_ for ids in depends.values() for id_ in ids})
        others = others.filtered(lambda other: not other.is_closed)
        if not others:
            return
        Task = self.sudo(False).with_context(active_test=False)
        seen = set(Task.search([("id", "in", others.ids)]).ids)
        others = {other.id: other for other in others}
        for task in self:
            waiting = [others[id_] for id_ in depends.get(task.id, ()) if id_ in others]
            if not waiting:
                continue
            task.pan_blocked_by_ids = self.browse(
                other.id for other in waiting if other.id in seen
            )
            start = task.pan_planned_start
            if not start or task.is_closed:
                continue
            before = [
                other
                for other in waiting
                if other.date_deadline and other.date_deadline > start
            ]
            if not before:
                continue
            if all(other.id in seen for other in before):
                task.pan_conflict = self.env._(
                    "Starts before %s is done",
                    ", ".join(other.display_name for other in before),
                )
            else:
                task.pan_conflict = self.env._(
                    "Starts before a task it waits for is done"
                )

    def _pan_get_depends(self):
        """``{task id: ids of all tasks it waits for}``, for the projects that work with dependencies. Not from the field
        itself: what was read of it before may hold only what this user sees, and what is read of it here would show
        them the rest."""
        depends = {}
        waiting = self.sudo().filtered("allow_task_dependencies")
        real = waiting.filtered(lambda task: isinstance(task.id, int))
        if real:
            groups = real._read_group(
                [("id", "in", real.ids), ("depend_on_ids", "!=", False)],
                ["depend_on_ids"],
                ["id:array_agg"],
            )
            for other, ids in groups:
                for id_ in ids:
                    depends.setdefault(id_, []).append(other.id)
        for task in waiting - real:
            # On a form that is not saved the tasks are not themselves either.
            depends[task.id] = task.depend_on_ids._origin.ids
        return depends

    # ---------------------------------------------------------------------------------------------- timeline

    def _pan_gantt_plan(self, vals):
        """A deadline is a promise: it stays, unless the task is planned after it. Without one a task of more than a day
        takes the days its people need for the allocated hours."""
        self.ensure_one()
        vals = dict(vals)
        start = fields.Datetime.to_datetime(vals["pan_planned_start"])
        if self.date_deadline and self.date_deadline > start:
            vals.pop("date_deadline")
        elif not self.pan_has_orders:
            self._pan_set_end(vals, start)
        if self.pan_has_orders:
            vals.pop("pan_planned_start")
        return super()._pan_gantt_plan(vals)

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        if not self.env.user._is_internal():
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        domain = Domain(domain)
        is_open = Domain("is_closed", "=", False)
        if field_name == "project_id":
            projects = [
                project
                for (project,) in self._read_group(domain & is_open, ["project_id"])
            ]
            return [
                {
                    "id": project.id,
                    "name": project.display_name if project else self.env._("Private"),
                }
                for project in projects
            ]
        if field_name == "user_ids":
            groups = self._read_group(domain & is_open, ["user_ids"])
            users = self.env["res.users"].union(*(user for (user,) in groups))
            # Who has nothing to do is who you look for, unless the search is about people.
            if not any(
                condition.field_expr.split(".")[0] == "user_ids"
                for condition in domain.iter_conditions()
            ):
                users |= users.search(
                    [
                        ("share", "=", False),
                        ("company_ids", "in", self.env.companies.ids),
                        ("all_group_ids", "in", self.env.ref(PEOPLE).ids),
                    ]
                )
            rows = [
                {"id": user.id, "name": user.name}
                for user in users.sorted(lambda user: (user.name or "").lower())
            ]
            return [{"id": False, "name": self.env._("Unassigned")}, *rows]
        return super()._pan_gantt_rows(field_name, domain, start, stop)

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name != "user_ids" or not self.env.user._is_internal():
            return info
        times = values._pan_get_user_row_info(start, stop)
        for user in values:
            info[user.id] = {
                **info.get(user.id, {}),
                "image": f"/web/image/res.users/{user.id}/avatar_128",
                **times.get(user.id, {}),
            }
        return info

    @api.model
    def _pan_gantt_marks(self, group_by, domain, start, stop):
        """Milestones: on the row of their project, or over all rows when there is one project."""
        marks = super()._pan_gantt_marks(group_by, domain, start, stop)
        Milestone = self.env["project.milestone"]
        if not self.env.user._is_internal() or not Milestone.has_access("read"):
            return marks
        by_project = bool(group_by) and group_by[-1] == "project_id"
        project_id = self.env.context.get("default_project_id")
        of_projects = Domain("project_id.allow_milestones", "=", True)
        if project_id:
            of_projects &= Domain("project_id", "=", project_id)
        elif not by_project:
            return marks
        milestones = Milestone.search(
            of_projects
            & Domain("deadline", ">=", fields.Date.to_date(start))
            & Domain("deadline", "<=", fields.Date.to_date(stop)),
            order="deadline, id",
        )
        for milestone in milestones:
            mark = {
                "at": fields.Date.to_string(milestone.deadline),
                "name": milestone.name,
                "danger": milestone.is_deadline_exceeded,
                "done": milestone.is_reached,
            }
            if by_project:
                mark["row"] = milestone.project_id.id
            marks.append(mark)
        return marks

    # ------------------------------------------------------------------------------------------------- views

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Allocated hours can be filled in without Timesheets too, which brings its own field for it."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "form" and "allow_timesheets" not in self._fields:
            for node in arch.xpath(
                "//group/field[@name='allocated_hours'][@invisible='1']"
            ):
                del node.attrib["invisible"]
                node.set("widget", "float_time")
        return arch, view
