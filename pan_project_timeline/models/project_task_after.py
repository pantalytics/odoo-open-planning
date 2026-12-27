# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from graphlib import CycleError, TopologicalSorter

from odoo import fields, models
from odoo.exceptions import LockError, UserError
from odoo.tools import SQL

from ..work_times import WorkTimes

START, STOP = "pan_planned_start", "date_deadline"
# More names than this nobody reads in a message.
NAMES = 5


class ProjectTask(models.Model):
    """What waits for a task moves along, when somebody says so."""

    _inherit = "project.task"

    def _pan_gantt_after(self, vals):
        """Offer to move what waits for this task and now starts too early. Nothing moves by itself."""
        # A drag is about what waits for this task, a new line about this one and what it waits for.
        waits = not {START, STOP} & vals.keys()
        if not self.env.user._is_internal() or (waits and "depend_on_ids" not in vals):
            return super()._pan_gantt_after(vals)
        moves, stays = self._pan_get_moves(waits)
        if not moves and not stays:
            return super()._pan_gantt_after(vals)
        message = self._pan_get_after_message(moves, stays)
        if not moves:
            return {"message": message}
        return {
            "message": message,
            "button": self.env._("Move Along"),
            "method": "pan_move_after",
            "args": [self._pan_format_moves(moves), waits],
        }

    def _pan_get_after_message(self, moves, stays):
        """The names of what moves and what stays; a task that this user does not see is counted, not named."""

        def names(tasks):
            seen = tasks.sudo(self.env.su)._filtered_access("read")
            words = seen[:NAMES].sudo().mapped("display_name")
            if more := len(tasks) - len(words):
                words.append(self.env._("%s more", more))
            return ", ".join(words)

        lines = []
        if moves:
            tasks = self.sudo().browse(task.id for task in moves)
            lines.append(
                self.env._(
                    "Start too early now: %s. Their deadlines move along.", names(tasks)
                )
            )
        if stays:
            lines.append(self.env._("Start too early and stay: %s.", names(stays)))
        return " ".join(lines)

    def _pan_format_moves(self, moves):
        """What was offered, for the screen to give back: ``[[id, old start, old stop, new start, new stop]]``."""
        return [
            [
                task.id,
                *(
                    fields.Datetime.to_string(moment) or False
                    for moment in (task[START], task[STOP], *move)
                ),
            ]
            for task, move in moves.items()
        ]

    def pan_move_after(self, offered, waits=False):
        """Move what waits for these tasks along, exactly as it was offered. Refuses when somebody changed something
        meanwhile that makes it another move: it is worked out again here, whatever the screen says.

        :param waits: the offer was about a new line, so about these tasks themselves too
        :return: the ids of what moved
        """
        self.check_access("write")
        if not self.env.user._is_internal():
            raise UserError(self.env._("Only employees plan tasks."))
        depends = self._pan_get_chain(waits)
        ids = {
            *self.ids,
            *depends,
            *(id_ for before in depends.values() for id_ in before),
        }
        try:
            self.sudo().browse(sorted(ids)).lock_for_update(allow_referencing=True)
        except LockError:
            self._pan_raise_changed()
        moves, __ = self._pan_get_moves(waits)
        if not moves or self._pan_format_moves(moves) != [
            list(move) for move in offered
        ]:
            self._pan_raise_changed()
        for task, (start, stop) in moves.items():
            vals = {START: start} | ({STOP: stop} if stop else {})
            task.sudo(self.env.su).write(vals)
        return [task.id for task in moves]

    def _pan_raise_changed(self):
        raise UserError(
            self.env._("Somebody changed this. The schedule is up to date again.")
        )

    # ------------------------------------------------------------------------------------------- working it out

    def _pan_get_moves(self, waits=False):
        """What has to move when these tasks are where they are now: the open tasks that wait for them and start too
        early, and those that wait for these. Never earlier than needed, and never backwards.

        :param waits: these tasks got something to wait for, and may have to move themselves
        :return: ``({task: (start, stop)}, tasks)``: the moments in UTC, and what starts too early and stays, as its
            work orders say when, as this user may not move it, or as nobody has the hours. Both in sudo
        """
        depends = self._pan_get_chain(waits)
        # In sudo: when a task can start depends on the ones this user does not see too.
        Task = self.sudo().with_context(active_test=False)
        ids = {
            *self.ids,
            *depends,
            *(id_ for before in depends.values() for id_ in before),
        }
        every = Task.browse(ids)
        waiting = every.filtered(
            lambda task: (
                task.id in depends
                and task[START]
                and not task.is_closed
                and task.allow_task_dependencies
            )
        )
        if not waiting:
            return {}, waiting
        mine = set(waiting.sudo(self.env.su)._filtered_access("write").ids)
        ends = {
            task.id: task[STOP] for task in every if task[STOP] and not task.is_closed
        }
        times = waiting._pan_get_work_times()
        pushing, moves, stays = set(self.ids), {}, Task.browse()
        if waits:
            pushing = {id_ for task_id in self.ids for id_ in depends.get(task_id, ())}
        for task in waiting._pan_sort(depends):
            before = [id_ for id_ in depends[task.id] if id_ in ends]
            if not any(ends[id_] > task[START] for id_ in before if id_ in pushing):
                continue
            move = None
            if task.id in mine and not task.pan_has_orders:
                after = max(ends[id_] for id_ in before)
                move = times.move(
                    task.user_ids.ids or [False], task[START], task[STOP], after
                )
            if not move:
                stays |= task
                continue
            moves[task] = move
            pushing.add(task.id)
            if move[1]:
                ends[task.id] = move[1]
        return moves, stays

    def _pan_get_chain(self, waits=False):
        """``{task id: ids it waits for}`` of everything that waits for these tasks, directly or not, and with ``waits``
        of these tasks too. In one query, in which a circle ends by itself."""
        if not self.ids:
            return {}
        self.env["project.task"].flush_model(["depend_on_ids"])
        return dict(
            self.env.execute_query(
                SQL(
                    """
                    WITH RECURSIVE chain(id) AS (
                        SELECT id FROM project_task WHERE id IN %(ids)s
                        UNION
                        SELECT rel.task_id
                          FROM task_dependencies_rel rel
                          JOIN chain ON rel.depends_on_id = chain.id
                    )
                    SELECT rel.task_id, ARRAY_AGG(rel.depends_on_id ORDER BY rel.depends_on_id)
                      FROM task_dependencies_rel rel
                      JOIN chain ON rel.task_id = chain.id
                     WHERE %(waits)s OR rel.task_id NOT IN %(ids)s
                  GROUP BY rel.task_id
                    """,
                    ids=tuple(self.ids),
                    waits=waits,
                )
            )
        )

    def _pan_sort(self, depends):
        """What comes first first. Odoo refuses a circle; the tasks of one that is there all the same are left out."""
        ids = set(self.ids)
        graph = {
            id_: [other for other in depends[id_] if other in ids]
            for id_ in sorted(ids)
        }
        while True:
            try:
                order = [*TopologicalSorter(graph).static_order()]
                return self.browse(order)
            except CycleError as error:
                circle = set(error.args[1])
                graph = {
                    id_: [other for other in before if other not in circle]
                    for id_, before in graph.items()
                    if id_ not in circle
                }

    def _pan_get_work_times(self):
        """The hours of the people of these tasks, by user id, and by False for the tasks of nobody."""
        resources = self.user_ids._pan_get_user_resources()
        resources[False] = self.user_ids._pan_get_company_resource()
        return WorkTimes(resources, min(self.mapped(START)))
