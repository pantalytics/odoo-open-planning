# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, datetime

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

MAX_RECORDS = 10000


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    @api.readonly
    def pan_gantt_load(
        self,
        domain,
        field_names,
        date_start,
        date_stop,
        group_by,
        period,
        limit=MAX_RECORDS,
    ):
        """Everything the Gantt view draws for one period, in one call.

        :param field_names: the fields of the view
        :param date_start, date_stop: the names of the fields a record starts and ends with
        :param group_by: the names of the fields the rows come from, outermost first
        :param period: ``start`` and ``stop`` in UTC, the stop not included, and ``first_day`` and ``last_day``,
            the same period as whole days of the reader, both included
        :return: ``records``; ``count``, how many there are when they are more than ``limit``; ``rows``, the rows
            that are there with or without records, or None when the records decide; ``info``, what is known about
            a row, by the value of the innermost group; ``names`` of the values of many2many groups; ``marks``,
            the days that matter
        """
        for name in (date_start, date_stop):
            if name not in self._fields or self._fields[name].type not in (
                "date",
                "datetime",
            ):
                raise ValidationError(
                    self.env._("%s is not a date of this model.", name)
                )
            if not self._fields[name]._description_sortable(self.env):
                raise ValidationError(
                    self.env._(
                        "%s is not stored in the database, so there is no timeline of it.",
                        name,
                    )
                )
        limit = min(limit or MAX_RECORDS, MAX_RECORDS)
        start, stop = (
            fields.Datetime.to_datetime(period[key]) for key in ("start", "stop")
        )
        self = self.with_context(
            pan_gantt_start=period["start"], pan_gantt_stop=period["stop"]
        )
        # A record that starts and ends at one moment counts too.
        before = (
            period["last_day"]
            if self._fields[date_start].type == "date"
            else fields.Datetime.to_string(stop)
        )
        after = (
            period["first_day"]
            if self._fields[date_stop].type == "date"
            else fields.Datetime.to_string(start)
        )
        in_period = Domain(
            date_start, "<=" if self._fields[date_start].type == "date" else "<", before
        )
        in_period &= Domain(
            date_stop, ">=" if self._fields[date_stop].type == "date" else ">", after
        )
        domain = Domain(domain)
        records = self.search(
            domain & in_period, limit=limit + 1, order=f"{date_start}, id"
        )
        count = len(records)
        if count > limit:
            records = records[:limit]
            count = self.search_count(domain & in_period)
        # The rows are made of the values of the last group, also when nobody asked to read it.
        values = records._pan_gantt_read(
            [*dict.fromkeys([*field_names, *group_by[-1:]])]
        )
        rows, info = None, {}
        if group_by:
            if len(group_by) == 1:
                rows = self._pan_gantt_rows(group_by[0], domain, start, stop)
            field = self._fields[group_by[-1]]
            if field.relational:
                shown = self.env[field.comodel_name]
                ids = {row["id"] for row in rows or () if row["id"]}
                for record in values:
                    value = record[group_by[-1]]
                    ids.update(
                        value
                        if field.type != "many2one"
                        else value[:1]
                        if value
                        else ()
                    )
                info = self._pan_gantt_row_info(
                    group_by[-1], shown.browse(ids), start, stop
                )
        return {
            "records": values,
            "count": count,
            "rows": rows,
            "info": info,
            "marks": self._pan_gantt_marks(group_by, domain, start, stop),
            "names": {
                name: {value.id: value.display_name for value in records[name]}
                for name in group_by
                if self._fields[name].type in ("many2many", "one2many")
            },
        }

    def _pan_gantt_read(self, field_names):
        """As ``read``. What is in the database is fetched with the rights of the reader, and then read from memory in
        sudo: Odoo asks for every single value whether they may read the field, which fetch() did already."""
        if not self:
            # fetch() on nothing checks no rights on fields, read() does.
            return self.read(field_names)
        self.fetch(field_names)
        stored = [
            name
            for name in field_names
            if self._fields[name].store
            and self._fields[name].type != "properties"
            and not self.env.registry.field_depends_context[self._fields[name]]
        ]
        values = self.sudo()._read_format(stored)
        others = self._read_format([name for name in field_names if name not in stored])
        return [{**a, **b} for a, b in zip(values, others, strict=True)]

    def pan_gantt_write(self, vals, seen):
        """Save a drag or a resize, unless somebody changed the record since the screen read it.

        Two people who drag at the same moment write the same row: the database lets one of them start over, and that
        one is refused here.

        :param vals: what the drag changes
        :param seen: what the screen showed of the record, ``{field name: value}`` as ``read`` gives it, with the id
            for a many2one: the dates, the fields of the rows and the many2one fields on the bar
        :return: what :meth:`_pan_gantt_after` offers, or True
        """
        self.check_access("write")
        self._pan_gantt_check_seen(seen)
        self.write(vals)
        if self.env.context.get("pan_gantt_is_one_of_many"):
            return True
        return self._pan_gantt_after(vals) or True

    @api.model
    def pan_gantt_write_many(self, changes):
        """Save the drag of several records at once: all of them, or none. One message says of each what is wrong.

        :param changes: ``[[id, vals, seen]]``, for each record what :meth:`pan_gantt_write` gets
        :return: what :meth:`_pan_gantt_after` offers for all of them together, or True
        """
        records = self.browse(id_ for id_, __, __ in changes)
        records.check_access("write")
        changes = self._pan_gantt_in_order(changes)
        many = self.with_context(pan_gantt_is_one_of_many=True).browse(
            id_ for id_, __, __ in changes
        )
        failed = {}
        # First whether all are as the screen showed them: writing one may change another.
        for is_check in (True, False):
            for record, (__, vals, seen) in zip(many, changes, strict=True):
                try:
                    with self.env.cr.savepoint():
                        if is_check:
                            record._pan_gantt_check_seen(seen)
                        else:
                            record.pan_gantt_write(vals, {})
                except UserError as error:
                    failed[record] = error.args[0]
            if failed:
                lines = [f"{one.display_name}: {why}" for one, why in failed.items()]
                nothing = self.env._("Nothing is moved.")
                raise UserError("\n".join([nothing, *lines]))
        written = {
            name: value for __, vals, __ in changes for name, value in vals.items()
        }
        return records._pan_gantt_after(written) or True

    def _pan_gantt_in_order(self, changes):
        """Later in time the last one first, earlier the first one: none lands where another one still is."""
        vals = changes[0][1] if changes else {}
        dates = (
            name
            for name, field in self._fields.items()
            if name in vals and field.type in ("date", "datetime")
        )
        name = next(dates, None)
        if not name or not vals[name]:
            return changes
        to_datetime = fields.Datetime.to_datetime
        old = {
            record.id: to_datetime(record[name]) or datetime.min
            for record in self.browse(id_ for id_, __, __ in changes)
        }
        is_later = to_datetime(vals[name]) > old[changes[0][0]]
        return sorted(changes, key=lambda change: old[change[0]], reverse=is_later)

    def _pan_gantt_after(self, vals):
        """What may have to follow a change by hand: a drag, a resize, a new dependency, or a time for a record that
        had none. Called after it is written, on the records that changed; it writes nothing itself.

        :param vals: what was written
        :return: False, or a dict for one question to the user, with

            * ``message``: what is the matter, such as "2 tasks start before this one ends."
            * ``method``: a public method of this model, called on the records when the user says yes. When it returns
              a list of ids, those are highlighted. Without it the message is shown without a button
            * ``args``: what the method gets, a list; optional
            * ``button``: the text of the button; optional, "Move Along" by default
            * ``ids``: the records the method is called on; optional, these by default
        """
        return False

    def pan_gantt_split(self, first, second, seen):
        """Cut a record in two, unless somebody changed it since the screen read it.

        :param first: where the first part ends, ``{name of the stop field: value}``
        :param second: where the second part starts, ``{name of the start field: value}``
        :param seen: what the screen showed of the record, as for :meth:`pan_gantt_write`
        :return: the ids of the new records
        """
        self.ensure_one()
        self.check_access("write")
        self._pan_gantt_check_seen(seen)
        [date_stop], [date_start] = first, second
        for name in (date_stop, date_start):
            if name not in self._fields or self._fields[name].type not in (
                "date",
                "datetime",
            ):
                raise ValidationError(
                    self.env._("%s is not a date of this model.", name)
                )
        stop = self._fields[date_stop].convert_to_cache(first[date_stop], self)
        start = self._fields[date_start].convert_to_cache(second[date_start], self)
        # Each part is shorter than the whole.
        if not (stop and start and stop < self[date_stop] and self[date_start] < start):
            raise UserError(self.env._("Choose a moment between start and end."))
        second = second | {date_stop: self[date_stop]}
        return self._pan_gantt_split(first, second).ids

    def _pan_gantt_split(self, first, second):
        """Cut this record in two, and return the new one.

        Override it for a model where more has to be divided than the time, such as an amount of hours, or where the
        parts have to know each other.

        :param first: the values that shorten this record, its end
        :param second: the values of the copy that takes over from there, its start and its end
        """
        # First shorter, so that the two never overlap.
        self.write(first)
        return self.copy(second)

    def pan_gantt_plan(self, vals, date_start, date_stop):
        """Give a record without dates the time and the row somebody chose for it, unless it got a time meanwhile.

        :param vals: the time, and what the row adds
        :param date_start, date_stop: the names of the date fields of the view
        :return: what :meth:`_pan_gantt_after` offers, or True
        """
        self.check_access("write")
        for record in self:
            if record[date_start] and record[date_stop]:
                raise UserError(
                    self.env._(
                        "Somebody changed this. The schedule is up to date again."
                    )
                )
        self._pan_gantt_plan(vals)
        return self._pan_gantt_after(vals) or True

    def _pan_gantt_plan(self, vals):
        """What choosing a record for an empty spot writes. Override it for a model where one of the dates may be
        there already and has to stay."""
        return self.write(vals)

    def _pan_gantt_check_seen(self, seen):
        """Refuse to save when a record is not as the screen showed it. Override it for a model where more has to be
        the same, or less."""
        for record in self:
            for name, value in seen.items():
                field = record._fields[name]
                now = field.convert_to_read(
                    record[name], record, use_display_name=False
                )
                if field.type in ("many2many", "one2many"):
                    now, value = set(now), set(value or ())
                if isinstance(now, date):
                    now = field.to_string(now)
                if (now or False) != (value or False):
                    raise UserError(
                        self.env._(
                            "Somebody changed this. The schedule is up to date again."
                        )
                    )

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """The rows to show for a group, with or without records in them, as a list of ``{"id", "name"}`` in the
        order they appear; ``id`` False is the row of records without a value. None: only what the records have.

        Follows the field's ``group_expand``, as the kanban view does. Override it for a model that has more to say.
        """
        field = self._fields[field_name]
        if not field.group_expand:
            return None
        if field.relational:
            values = field.determine_group_expand(
                self, self.env[field.comodel_name], list(domain)
            )
            return [
                {"id": value.id, "name": value.display_name} for value in values.sudo()
            ]
        names = (
            dict(field._description_selection(self.env))
            if field.type == "selection"
            else {}
        )
        return [
            {"id": v, "name": names.get(v, v)}
            for v in field.determine_group_expand(self, [], list(domain))
        ]

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        """What the view shows of a row besides its records: ``{id: {...}}`` with any of

        * ``unavailable``: a list of ``(start, stop, reason)`` in UTC, drawn as closed; reason may be False.
          With True as a fourth value it is drawn lighter: closed perhaps, such as time off somebody asked for
        * ``capacity``: a number in the unit of the view's ``capacity`` field, what fits in the period
        * ``image``: the address of a picture
        * ``note``: a few words under the name

        :param values: the records the rows stand for
        """
        return {}

    @api.model
    def _pan_gantt_marks(self, group_by, domain, start, stop):
        """Days that matter, drawn as a flag with a name, as a list of dicts:

        * ``at``: a date, its end is where the flag is, or a moment in UTC
        * ``name``
        * ``row``: the id of the innermost group the mark belongs to; without it the mark goes over all rows
        * ``danger``: True draws it red
        * ``done``: True draws it as passed

        :param group_by: the names of the fields the rows come from, outermost first
        """
        return []
