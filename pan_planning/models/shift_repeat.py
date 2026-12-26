# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError

from ..tools import PLANNER

RULE = (
    "repeat_interval",
    "repeat_unit",
    "repeat_type",
    "repeat_until",
    "repeat_number",
)


class PlanningShift(models.Model):
    """A shift that comes back. The rule is on the repeat; the form shows and changes it on the shift."""

    _inherit = "pan.planning.shift"

    repeat_id = fields.Many2one(
        "pan.planning.repeat",
        "Repeat",
        readonly=True,
        index="btree_not_null",
        ondelete="set null",
        groups=PLANNER,
    )
    repeat_index = fields.Integer(readonly=True)
    repeat_changed = fields.Boolean("Differs From Repeat", copy=False, readonly=True)
    repeat_scope = fields.Selection(
        [("this", "This shift"), ("later", "This and later shifts")],
        "Change",
        compute="_compute_repeat_scope",
        readonly=False,
    )
    is_repeated = fields.Boolean(
        "Repeat Shift", compute="_compute_repeat", readonly=False, compute_sudo=True
    )
    repeat_interval = fields.Integer(
        "Every", compute="_compute_repeat", readonly=False, compute_sudo=True
    )
    repeat_unit = fields.Selection(
        [("day", "Days"), ("week", "Weeks"), ("month", "Months"), ("year", "Years")],
        "Unit",
        compute="_compute_repeat",
        readonly=False,
        compute_sudo=True,
    )
    repeat_type = fields.Selection(
        [("forever", "Forever"), ("until", "Until"), ("number", "Number of Shifts")],
        "Ends",
        compute="_compute_repeat",
        readonly=False,
        compute_sudo=True,
    )
    repeat_until = fields.Date(
        "Until", compute="_compute_repeat", readonly=False, compute_sudo=True
    )
    repeat_number = fields.Integer(
        "Number", compute="_compute_repeat", readonly=False, compute_sudo=True
    )

    _repeat_index_unique = models.Constraint(
        "UNIQUE(repeat_id, repeat_index)", "This shift of the repeat is already there."
    )

    def _compute_repeat_scope(self):
        self.repeat_scope = "this"

    @api.depends("repeat_id")
    def _compute_repeat(self):
        single = self.filtered(lambda shift: not shift.repeat_id)
        single.is_repeated = False
        single.repeat_interval = 1
        single.repeat_unit = "week"
        single.repeat_type = "forever"
        single.repeat_until = False
        single.repeat_number = 10
        for shift in self - single:
            shift.is_repeated = True
            for name in RULE:
                shift[name] = shift.repeat_id[name]

    @api.model
    def _pop_repeat_values(self, vals):
        """Take what is about the repeat out of the values."""
        vals.pop("repeat_scope", None)
        return {name: vals.pop(name) for name in ("is_repeated", *RULE) if name in vals}

    def _start_repeat(self, rule):
        """Make this shift the first of a repeat, and the ones after it."""
        self.ensure_one()
        rule = {name: rule.get(name, self[name]) for name in RULE}
        # Planners read repeats and change them through shifts only.
        repeat = (
            self.env["pan.planning.repeat"]
            .sudo()
            .create(
                {
                    **rule,
                    "company_id": self.company_id.id,
                    "tz": self._get_tz(),
                    "first_start": self.start,
                    "first_stop": self.stop,
                    "shift_values": self._get_copied_values(),
                }
            )
        )
        super().write(
            {"repeat_id": repeat.id, "repeat_index": 0, "repeat_changed": False}
        )
        repeat._generate()
        return repeat

    def _get_later(self):
        """This shift and the ones after it in its repeat."""
        self.ensure_one()
        return self.search(
            [
                ("repeat_id", "=", self.repeat_id.id),
                ("repeat_index", ">=", self.repeat_index),
            ]
        )

    def _write_repeated(self, vals, rule, scope):
        for shift in self.sorted("start"):
            repeat = shift.sudo().repeat_id
            asked = {
                name: value
                for name, value in rule.items()
                if name in RULE and value != shift[name]
            }
            if not repeat:
                shift._write_shifts(vals)
                if rule.get("is_repeated"):
                    shift._start_repeat(rule)
            elif rule.get("is_repeated") is False:
                shift._stop_repeat()
                shift._write_shifts(vals)
            elif asked or scope == "later":
                shift._write_later(vals, asked)
            else:
                shift._write_shifts(vals)
        return True

    def _claim_repeat(self):
        repeat = self.sudo().repeat_id
        self.env.cr.execute(
            "SELECT id FROM pan_planning_repeat WHERE id = %s FOR UPDATE", [repeat.id]
        )
        repeat.invalidate_recordset()
        return repeat

    def _write_later(self, vals, rule):
        """Change this shift and the later ones: they go on as a repeat of their own, that starts here.

        A shift that was changed by itself stays as it is, one that was deleted stays away.
        """
        self.ensure_one()
        old = self._claim_repeat()
        later, index = self._get_later(), self.repeat_index
        times = (self.start, self.stop)
        self._write_shifts(vals)
        values = {name: old[name] for name in RULE}
        if old.repeat_type == "number":
            values["repeat_number"] = max(old.repeat_number - index, 1)
        values.update(rule)
        if (self.start, self.stop) == times and values[
            "repeat_unit"
        ] == old.repeat_unit:
            # Go on counting from where it began, or the 31st is the 28th for good after February.
            anchor = {"first_step": old.first_step + old.repeat_interval * index}
        else:
            anchor = {
                "tz": self._get_tz(),
                "first_start": self.start,
                "first_stop": self.stop,
                "first_step": 0,
            }
        new = old.copy(
            {
                **values,
                **anchor,
                "last_index": max(old.last_index - index, 0),
                "next_start": False,
                "shift_values": self._get_copied_values(),
            }
        )
        if index:
            old._end_before(index)
        kept, gone = self.browse(), self.browse()
        shift_values = new._get_shift_values()
        for shift in later:
            number = shift.repeat_index - index
            occurrence = new._get_occurrence(number)
            if not occurrence:
                gone |= shift
                continue
            place = {"repeat_id": new.id, "repeat_index": number}
            if shift == self:
                place["repeat_changed"] = (self.start, self.stop) != occurrence
            elif not shift.repeat_changed:
                place.update(shift_values, start=occurrence[0], stop=occurrence[1])
            shift.with_context(pan_planning_generating=True)._write_shifts(place)
            kept |= shift
        gone.unlink()
        if not index:
            old.unlink()
        new._generate()
        return kept

    def _stop_repeat(self):
        """This shift stays, by itself; the later ones go."""
        self.ensure_one()
        repeat = self._claim_repeat()
        later, index = self._get_later() - self, self.repeat_index
        later.unlink()
        if index:
            repeat._end_before(index)
        super().write({"repeat_id": False, "repeat_index": 0, "repeat_changed": False})
        if not index:
            repeat.unlink()

    def _unlink_later(self):
        shifts = self.browse()
        for repeat, group in self.grouped("repeat_id").items():
            if not repeat:
                shifts |= group
                continue
            first = group.sorted("repeat_index")[0]
            first._claim_repeat()
            shifts |= first._get_later()
            repeat.sudo()._end_before(first.repeat_index)
        return shifts.with_context(repeat_scope=False).unlink()

    def action_all_repeated(self):
        if not self.repeat_id:
            raise UserError(self.env._("This shift does not repeat."))
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_planning.action_shift_list"
        )
        return {
            **action,
            "domain": [("repeat_id", "=", self.repeat_id.id)],
            "context": {},
        }
