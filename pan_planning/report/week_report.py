# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import format_date
from odoo.tools.misc import format_time

from ..tools import to_local


class PlanningShift(models.Model):
    _inherit = "pan.planning.shift"

    def action_print_week(self):
        """From the timeline: the week on the screen, with its filter."""
        self.check_access("read")
        context = self.env.context
        if context.get("pan_gantt_scale") != "week":
            raise UserError(self.env._("Show a week first."))
        names = ("first_day", "start", "stop", "domain")
        data = {name: context.get(f"pan_gantt_{name}") for name in names}
        report = self.env.ref("pan_planning.action_report_week")
        return report.report_action([], data=data, config=False)


class WeekReport(models.AbstractModel):
    """A week for on the wall: a row for everybody, a column for every day. Time off is not on it, as that is for
    planners."""

    _name = "report.pan_planning.report_week"
    _description = "Schedule of a Week"

    @api.model
    def _get_report_values(self, docids, data=None):
        shifts = self.env["pan.planning.shift"]
        shifts.check_access("read")
        shifts = shifts.with_context(
            pan_gantt_start=data["start"], pan_gantt_stop=data["stop"]
        )
        monday = fields.Date.to_date(data["first_day"])
        days = [monday + timedelta(days=number) for number in range(7)]
        domain = Domain(data.get("domain") or Domain.TRUE)
        midnight = datetime.combine(monday, time.min)
        # A day around it, as every resource has its own clock.
        shifts = shifts.search(
            shifts._get_timeline_domain(domain)
            & Domain("start", "<", midnight + timedelta(days=8))
            & Domain("stop", ">", midnight - timedelta(days=1))
        )
        cells = defaultdict(list)
        for shift in shifts:
            for day, times in self._get_days(shift):
                if day in days:
                    cells[shift.resource_id.id, day].append(
                        self._get_cell(shift, times)
                    )
        busy = {resource_id for resource_id, __ in cells}
        rows = shifts._pan_gantt_rows(
            "resource_id",
            domain,
            *(fields.Datetime.to_datetime(data[name]) for name in ("start", "stop")),
        )
        rows = [row for row in rows if row["id"] or False in busy]
        known = {row["id"] for row in rows}
        rows += [
            {"id": resource.id, "name": resource.name}
            for resource in shifts.resource_id
            if resource.id in busy - known
        ]
        return {
            "company": self.env.company,
            "week": monday.isocalendar().week,
            "period": " - ".join(
                format_date(self.env, day) for day in (days[0], days[-1])
            ),
            "days": [
                format_date(self.env, day, date_format="EEE d MMM") for day in days
            ],
            "rows": [
                {"name": row["name"], "cells": [cells[row["id"], day] for day in days]}
                for row in rows
            ],
        }

    def _get_days(self, shift):
        """The days a shift is printed on, by the clock it is planned by, with its times. A night is on the day it
        starts, one of more days on each of them."""
        tz = shift._get_tz()
        start, stop = to_local(shift.start, tz), to_local(shift.stop, tz)
        first, last = (
            format_time(self.env, moment, tz=tz, time_format="short")
            for moment in (shift.start, shift.stop)
        )
        if stop - start <= timedelta(days=1):
            return [(start.date(), f"{first} - {last}")]
        end = (stop - timedelta(seconds=1)).date()
        result = [(start.date(), f"{first} →")]
        day = start.date() + timedelta(days=1)
        while day < end:
            result.append((day, "→"))
            day += timedelta(days=1)
        return [*result, (end, f"→ {last}")]

    def _get_cell(self, shift, times):
        status = dict(shift._fields["state"]._description_selection(self.env))
        mark = status["draft"] if shift.state == "draft" else False
        if shift.state == "published" and shift.to_resend:
            mark = shift._fields["to_resend"]._description_string(self.env)
        return {
            "times": times,
            "details": ", ".join(shift._get_mail_details(shift)),
            "mark": mark,
        }
