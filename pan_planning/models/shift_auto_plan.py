# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import Counter

from odoo import api, fields, models
from odoo.fields import Domain

from ..availability import OUTSIDE, PAST, Availability, get_reasons, get_resources
from ..tools import take_turns, to_local


class PlanningShift(models.Model):
    """Auto Plan: open shifts to who has the role, is free and has hours left."""

    _inherit = "pan.planning.shift"

    def action_auto_plan(self):
        """From the list the open shifts that are selected, from the timeline those on the screen."""
        self.check_access("write")
        if self:
            result = self._auto_plan()
        else:
            context = self.env.context
            start, stop = (
                fields.Datetime.to_datetime(context.get(f"pan_gantt_{name}"))
                for name in ("start", "stop")
            )
            domain = self._get_timeline_domain(context.get("pan_gantt_domain"))
            result = self._auto_plan_period(start, stop, domain)
        return self._get_auto_plan_action(result)

    @api.model
    def _auto_plan_period(self, start, stop, domain):
        """What Auto Plan does on the timeline. A module that has more to plan there adds it to the result."""
        if not start or not stop:
            return self.browse()._auto_plan()
        return self.search(
            domain
            & Domain("resource_id", "=", False)
            & Domain("start", "<", stop)
            & Domain("stop", ">", start)
            & Domain("start", ">", fields.Datetime.now())
            & Domain("company_id", "in", self.env.companies.ids)
        )._auto_plan()

    def _auto_plan(self):
        """Give the open ones of these shifts that did not start yet to somebody.

        A draft stays a draft. One that is published is changed, as when a planner drags it: people see it as it was
        sent until the next Publish. Of a repeat only this one changes.

        :return: ``{"given": shifts, "single": of a repeat, by themselves only since now, "made": new ones,
            "notes": sentences on what is left}``
        """
        self.check_access("write")
        nothing = self.browse()
        # Somebody can take one of these at the same moment: as there, first the shift and then the person.
        mine = self.exists()
        mine._claim()
        now = fields.Datetime.now()
        still_open = mine.filtered(lambda shift: not shift.resource_id)
        mine = still_open.filtered(lambda shift: shift.start > now)
        result = {"given": nothing, "single": nothing, "made": nothing, "notes": []}
        if not still_open:
            return result
        resources = get_resources(self.env, mine.role_id, mine.company_id)
        take_turns(resources)
        availability = Availability(
            resources,
            min(mine.mapped("start"), default=now),
            max(mine.mapped("stop"), default=now),
        )

        def by_choice(shift):
            """Per day first what the fewest can do, or they are gone when its turn comes."""
            people = availability.with_role(shift.role_id, shift.company_id)
            day = to_local(shift.start, shift._get_tz()).date()
            return day, len(people), shift.start, shift.id

        people, left = {}, Counter({PAST: len(still_open - mine)})
        for shift in mine.sorted(by_choice):
            found, reason = availability.find(
                shift.role_id,
                shift.company_id,
                shift.start,
                shift.stop,
                shift.allocated_percentage,
            )
            if found:
                people[shift] = found[0]
            else:
                left[reason] += 1
        given = nothing.union(*people)
        result["given"] = given
        result["single"] = given.filtered(
            lambda shift: shift.sudo().repeat_id and not shift.repeat_changed
        )
        for (resource, role), shifts in given.grouped(
            lambda shift: (people[shift], shift.role_id)
        ).items():
            shifts._write_shifts({"resource_id": resource.id, "role_id": role.id})
        if left.total():
            result["notes"].append(
                self.env._(
                    "Open shifts left: %(count)s (%(reasons)s).",
                    count=left.total(),
                    reasons=self._get_auto_plan_reasons(left),
                )
            )
        if left[OUTSIDE]:
            result["notes"].append(
                self.env._("Change the shifts or the working hours.")
            )
        return result

    @api.model
    def _get_auto_plan_reasons(self, left):
        """Nobody Free: 3, Time Off: 1. The most first."""
        names = get_reasons(self.env)
        return ", ".join(
            f"{names[reason]}: {count}"
            for reason, count in sorted(left.items(), key=lambda row: (-row[1], row[0]))
            if count
        )

    def _get_auto_plan_action(self, result):
        """Say how many, with the way to see them and to undo it."""
        planned = result["given"] | result["made"]
        if planned:
            message = self.env._("Shifts planned: %s.", len(planned))
        else:
            message = self.env._("Nothing planned.")
        params = {
            "message": " ".join([message, *result["notes"]]),
            "type": "success" if planned and not result["notes"] else "warning",
        }
        if planned:
            params["show"] = {
                **self.env["ir.actions.act_window"]._for_xml_id(
                    "pan_planning.action_shift_list"
                ),
                "name": self.env._("Auto Plan"),
                "domain": [("id", "in", planned.ids)],
                "context": {},
            }
            params["undo"] = [
                {
                    "id": shift.id,
                    "seen": seen,
                    "made": shift in result["made"],
                    "single": shift in result["single"],
                }
                for shift, seen in planned._get_last_write().items()
            ]
        action = {
            "type": "ir.actions.client",
            "tag": "pan_planning.auto_plan",
            "params": params,
        }
        if not self.env.context.get("pan_gantt_scale"):
            # A list or a form reads itself again when the action closes; the timeline does so by itself.
            params["next"] = {"type": "ir.actions.act_window_close"}
        return action

    def _get_last_write(self):
        """``{shift: when it was last changed}``, to the microsecond: whether it is still as it was."""
        self.flush_recordset()
        self.invalidate_recordset(["write_date"], flush=False)
        return {shift: shift.write_date.isoformat() for shift in self}

    @api.model
    def action_undo_auto_plan(self, rows):
        """Make shifts open again that Auto Plan gave to somebody, and remove what it made. One that was changed,
        published or taken since stays as it is.

        :param rows: ``undo`` of the action of Auto Plan
        """
        self.check_access("write")
        rows = {row["id"]: row for row in rows}
        shifts = self.browse(rows).exists()
        shifts.check_access("write")
        shifts._claim()
        same = self.browse(
            shift.id
            for shift, seen in shifts._get_last_write().items()
            if rows[shift.id]["seen"] == seen
        )
        made = same.filtered(lambda shift: rows[shift.id].get("made"))
        single = (same - made).filtered(lambda shift: rows[shift.id].get("single"))
        for role, group in (same - made).grouped("role_id").items():
            values = {"resource_id": False, "role_id": role.id}
            (group - single)._write_shifts(values)
            # It is what its repeat says again.
            again = (group & single).with_context(pan_planning_generating=True)
            again._write_shifts({**values, "repeat_changed": False})
        made.unlink()
        message = self.env._("Shifts undone: %s.", len(same))
        kept = len(rows) - len(same)
        if kept:
            message += " " + self.env._("Changed since, and kept: %s.", kept)
        return {"message": message, "type": "warning" if kept else "success"}
