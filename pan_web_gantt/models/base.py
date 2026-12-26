# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError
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
            a row, by the value of the innermost group; ``names`` of the values of many2many groups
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
        rows, info = None, {}
        if group_by:
            if len(group_by) == 1:
                rows = self._pan_gantt_rows(group_by[0], domain, start, stop)
            field = self._fields[group_by[-1]]
            if field.relational:
                shown = records.mapped(group_by[-1])
                ids = {row["id"] for row in rows or () if row["id"]} | set(shown._ids)
                info = self._pan_gantt_row_info(
                    group_by[-1], shown.browse(ids), start, stop
                )
        return {
            "records": records.read(field_names),
            "count": count,
            "rows": rows,
            "info": info,
            "names": {
                name: {value.id: value.display_name for value in records[name]}
                for name in group_by
                if self._fields[name].type in ("many2many", "one2many")
            },
        }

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
