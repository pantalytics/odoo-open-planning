# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import ValidationError

from ..tools import to_local, to_utc

_logger = logging.getLogger(__name__)

BATCH = 200
# The most times a person may choose.
MOST = 999


class PlanningRepeat(models.Model):
    """What repeated shifts have in common. Every occurrence is counted from the first start
    by the clock of ``tz``, so a shift of the 31st comes back on the 31st after a short month."""

    _name = "pan.planning.repeat"
    _description = "Shift Repeat"

    company_id = fields.Many2one("res.company", required=True, index=True)
    tz = fields.Selection(_tz_get, "Timezone", required=True)
    repeat_interval = fields.Integer("Every", default=1, required=True)
    repeat_unit = fields.Selection(
        [("day", "Days"), ("week", "Weeks"), ("month", "Months"), ("year", "Years")],
        default="week",
        required=True,
    )
    repeat_type = fields.Selection(
        [("forever", "Forever"), ("until", "Until"), ("number", "Number of Shifts")],
        default="forever",
        required=True,
    )
    repeat_until = fields.Date("Until")
    repeat_number = fields.Integer("Number")
    first_start = fields.Datetime(required=True)
    first_stop = fields.Datetime(required=True)
    first_step = fields.Integer(
        default=0,
        help="How many units after the first start occurrence 0 is, for a repeat that goes on with another one.",
    )
    last_index = fields.Integer(default=0, help="The last occurrence that was made.")
    next_start = fields.Datetime(
        index=True, help="The next occurrence to make; empty when there is none."
    )
    shift_values = fields.Json(help="What a new shift gets.")
    shift_ids = fields.One2many("pan.planning.shift", "repeat_id", "Shifts")

    _check_interval = models.Constraint(
        "CHECK(repeat_interval BETWEEN 1 AND 999)", "Repeat every 1 to 999 times."
    )

    @api.constrains("repeat_type", "repeat_until", "repeat_number", "first_start")
    def _check_end(self):
        for repeat in self:
            if repeat.repeat_type == "until" and not repeat.repeat_until:
                raise ValidationError(
                    self.env._("Choose until when the shift repeats.")
                )
            if (
                repeat.repeat_type == "until"
                and repeat.repeat_until < to_local(repeat.first_start, repeat.tz).date()
            ):
                raise ValidationError(
                    self.env._("The repeat ends before the shift starts.")
                )
            if repeat.repeat_type == "number" and not 1 <= repeat.repeat_number <= MOST:
                raise ValidationError(self.env._("A shift repeats 1 to 999 times."))

    def _get_occurrence(self, index):
        """Start and stop in UTC of an occurrence, or None when the repeat has ended before it."""
        self.ensure_one()
        step = relativedelta(
            **{f"{self.repeat_unit}s": self.first_step + self.repeat_interval * index}
        )
        start, stop = (
            to_local(moment, self.tz) for moment in (self.first_start, self.first_stop)
        )
        length = stop - start
        start += step
        if self.repeat_type == "until" and start.date() > self.repeat_until:
            return None
        if self.repeat_type == "number" and index >= self.repeat_number:
            return None
        start, stop = to_utc(start, self.tz), to_utc(start + length, self.tz)
        return start, max(stop, start + timedelta(minutes=1))

    def _get_horizon(self):
        self.ensure_one()
        return fields.Datetime.now() + relativedelta(
            months=self.company_id.pan_planning_months_ahead
        )

    def _generate(self, limit=None):
        """Make the shifts up to the horizon, at most ``limit``. The caller has the repeat locked, and an index is
        only ever used once, so a shift that was deleted does not come back.

        :return: whether everything up to the horizon is there
        """
        self.ensure_one()
        horizon = self._get_horizon()
        index, vals_list, is_done = self.last_index, [], True
        occurrence = self._get_occurrence(index + 1)
        while occurrence and occurrence[0] <= horizon:
            if limit is not None and len(vals_list) >= limit:
                is_done = False
                break
            index += 1
            start, stop = occurrence
            vals_list.append(
                {
                    **self._get_shift_values(),
                    "start": start,
                    "stop": stop,
                    "repeat_id": self.id,
                    "repeat_index": index,
                }
            )
            occurrence = self._get_occurrence(index + 1)
        self.write({"last_index": index, "next_start": occurrence and occurrence[0]})
        self.env["pan.planning.shift"].sudo().with_context(
            pan_planning_generating=True
        ).create(vals_list)
        return is_done

    def _get_shift_values(self):
        """The values for a new shift. What is gone or archived since is left out."""
        values = dict(self.shift_values or {})
        shift_fields = self.env["pan.planning.shift"]._fields
        for name, value in values.items():
            field = shift_fields.get(name)
            if field and field.type == "many2one" and value:
                record = self.env[field.comodel_name].sudo().browse(value).exists()
                if not record or ("active" in record._fields and not record.active):
                    values[name] = False
        return {name: value for name, value in values.items() if name in shift_fields}

    def _runs_between(self, start, stop):
        """Whether the repeat itself has an occurrence in a period, made or not."""
        self.ensure_one()
        index = 0
        while occurrence := self._get_occurrence(index):
            if occurrence[0] >= stop:
                return False
            if occurrence[0] >= start:
                return True
            index += 1
        return False

    def _end_before(self, index):
        """No occurrence from ``index`` on."""
        self.ensure_one()
        if index > MOST:
            # A repeat without an end, or until a day, can be longer than the number a person may choose.
            last = self._get_occurrence(index - 1)
            end = {
                "repeat_type": "until",
                "repeat_until": to_local(last[0], self.tz).date(),
            }
        else:
            end = {"repeat_type": "number", "repeat_number": max(index, 1)}
        self.write(
            {
                **end,
                "last_index": max(index - 1, 0),
                "next_start": False,
            }
        )

    @api.model
    def _cron_generate(self):
        """Make the shifts of the coming months, one batch per transaction. A repeat another job or a user works
        on is skipped, the next run takes it."""
        skipped = set()
        while True:
            due = self._search_due() - self.browse(skipped)
            if not due:
                break
            repeat = due[:1].try_lock_for_update()
            if not repeat:
                skipped.add(due[0].id)
                continue
            try:
                with self.env.cr.savepoint():
                    repeat._generate(limit=BATCH)
            except Exception:
                _logger.exception("Repeat %s: no new shifts", repeat.id)
                skipped.add(repeat.id)
            if not self.env["ir.cron"]._commit_progress(1, remaining=len(due) - 1):
                break

    @api.model
    def _search_due(self):
        due = self.browse()
        for company in self.env["res.company"].sudo().search([]):
            horizon = fields.Datetime.now() + relativedelta(
                months=company.pan_planning_months_ahead
            )
            due |= self.search(
                [("company_id", "=", company.id), ("next_start", "<=", horizon)],
                order="next_start, id",
            )
        return due
