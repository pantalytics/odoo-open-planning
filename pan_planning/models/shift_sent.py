# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.tools import SQL

from ..tools import PLANNER


class PlanningShift(models.Model):
    """What employees were told about a shift. They see that, and nothing of what the planner does with it since,
    until the planner publishes again.

    A published shift without the mark Changed is what they were told. Before any other shift is changed what was
    told is put aside in the ``sent_`` fields, and ``pan.planning.schedule`` shows those.
    """

    _inherit = "pan.planning.shift"

    sent_resource_id = fields.Many2one(
        "resource.resource",
        "Sent To",
        copy=False,
        readonly=True,
        groups=PLANNER,
        index="btree_not_null",
    )
    sent_company_id = fields.Many2one(
        "res.company", copy=False, readonly=True, groups=PLANNER
    )
    sent_start = fields.Datetime(copy=False, readonly=True, groups=PLANNER)
    sent_stop = fields.Datetime(copy=False, readonly=True, groups=PLANNER)
    sent_role_id = fields.Many2one(
        "pan.planning.role", copy=False, readonly=True, groups=PLANNER
    )
    sent_note = fields.Text(copy=False, readonly=True, groups=PLANNER)
    sent_hours = fields.Float(copy=False, readonly=True, groups=PLANNER)
    sent_properties = fields.Json(copy=False, readonly=True, groups=PLANNER)

    @api.model
    def _get_told_fields(self):
        """What employees see of a shift, and where it is kept once it was sent. A module that shows them more adds
        its field here, and one with the same name to the schedule and to the cancelled shifts."""
        return {
            "company_id": "sent_company_id",
            "resource_id": "sent_resource_id",
            "start": "sent_start",
            "stop": "sent_stop",
            "role_id": "sent_role_id",
            "note": "sent_note",
            "allocated_hours": "sent_hours",
            "properties": "sent_properties",
        }

    @api.model
    def _sql_is_live(self):
        return SQL("(shift.state = 'published' AND shift.to_resend IS NOT TRUE)")

    @api.model
    def _sql_differs(self):
        """Whether a shift is not what was sent. Nothing, no and an empty text are the same to who reads it."""

        def value(name, kind):
            column = SQL.identifier("shift", name)
            if kind == "float":
                return SQL("ROUND(%s::numeric, 2)", column)
            if kind == "text":
                return SQL("COALESCE(%s, '')", column)
            if kind == "properties":
                return SQL(
                    """(SELECT jsonb_object_agg(key, value) FROM jsonb_each(%s)
                         WHERE value NOT IN ('null', 'false', '""', '[]'))""",
                    column,
                )
            return column

        return SQL(
            "(%s)",
            SQL(" OR ").join(
                SQL(
                    "%s IS DISTINCT FROM %s",
                    value(name, self._fields[name].type),
                    value(sent, self._fields[name].type),
                )
                for name, sent in self._get_told_fields().items()
            ),
        )

    def _keep_sent(self):
        """Put aside what employees see of these shifts, before it changes."""
        if not self:
            return
        told = self._get_told_fields()
        self.flush_recordset([*told, *told.values(), "state", "to_resend"])
        self.env.cr.execute(
            SQL(
                "UPDATE pan_planning_shift shift SET %s WHERE id IN %s AND %s AND (sent_start IS NULL OR %s)",
                SQL(", ").join(
                    SQL("%s = %s", SQL.identifier(sent), SQL.identifier("shift", name))
                    for name, sent in told.items()
                ),
                tuple(self.ids),
                self._sql_is_live(),
                self._sql_differs(),
            )
        )
        self.invalidate_recordset([*told.values()], flush=False)

    def _mark_changed(self):
        """Mark what differs from what was sent; what is as it was again needs no news."""
        if not self:
            return
        told = self._get_told_fields()
        self.flush_recordset([*told, *told.values(), "state", "to_resend"])
        is_changed = SQL(
            "(state = 'published' AND sent_start IS NOT NULL AND %s)",
            self._sql_differs(),
        )
        self.env.cr.execute(
            SQL(
                "UPDATE pan_planning_shift shift SET to_resend = %s WHERE id IN %s AND to_resend IS DISTINCT FROM %s",
                is_changed,
                tuple(self.ids),
                is_changed,
            )
        )
        self.invalidate_recordset(["to_resend"], flush=False)

    def _forget_sent(self):
        self._write_shifts(
            {
                **dict.fromkeys(self._get_told_fields().values(), False),
                "to_resend": False,
            }
        )

    def _get_told(self):
        """``{shift: values}`` of the shifts employees were told about, as they see them now."""
        schedule = self.env["pan.planning.schedule"].sudo()
        return {
            row.shift_id.with_env(self.env): {
                name: row[name] for name in self._get_told_fields()
            }
            for row in schedule.search([("shift_id", "in", self.ids)])
        }

    def _filter_as_sent(self):
        """The shifts that are what was sent, although they wait to be published."""
        if not self:
            return self
        told = self._get_told_fields()
        self.flush_recordset([*told, *told.values()])
        rows = self.env.execute_query(
            SQL(
                "SELECT id FROM pan_planning_shift shift WHERE id IN %s AND sent_start IS NOT NULL AND NOT %s",
                tuple(self.ids),
                self._sql_differs(),
            )
        )
        return self.browse(id_ for (id_,) in rows)

    @api.ondelete(at_uninstall=False)
    def _unlink_tell(self):
        """A shift somebody has, and that is still to come, stays on their schedule until the planner publishes. Then
        they hear that it is cancelled."""
        if not self:
            return
        names = SQL(", ").join(SQL.identifier(name) for name in self._get_told_fields())
        self.env.execute_query(
            SQL(
                """INSERT INTO pan_planning_cancelled (%(names)s, shift_number, create_uid, write_uid, create_date, write_date)
                   SELECT %(names)s, shift_number, %(uid)s, %(uid)s, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
                     FROM %(schedule)s AS schedule
                    WHERE shift_id IN %(ids)s AND resource_id IS NOT NULL AND stop > %(now)s
                RETURNING id""",
                names=names,
                uid=self.env.uid,
                schedule=self.env["pan.planning.schedule"]._table_sql,
                ids=tuple(self.ids),
                now=fields.Datetime.now(),
            )
        )
        self.env["pan.planning.schedule"].invalidate_model(flush=False)
