# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class EventTrack(models.Model):
    _inherit = "event.track"

    @api.model
    def default_get(self, fields_list):
        """The length of the spot that somebody drew on the timeline: the form asks for a duration, not for an end."""
        values = super().default_get(fields_list)
        start, stop = (
            fields.Datetime.to_datetime(self.env.context.get(f"default_{name}"))
            for name in ("date", "date_end")
        )
        if (
            start
            and stop
            and "duration" in fields_list
            and "default_duration" not in self.env.context
        ):
            values["duration"] = (stop - start).total_seconds() / 3600
        return values

    def pan_gantt_write(self, vals, seen):
        """Start, end and duration follow from each other: with an end alone Odoo would move the start."""
        if not {"date", "date_end"} & vals.keys():
            return super().pan_gantt_write(vals, seen)
        for track in self:
            start, stop = (
                fields.Datetime.to_datetime(vals.get(name, track[name]))
                for name in ("date", "date_end")
            )
            values = {**vals, "date": start, "date_end": stop}
            if start and stop:
                values["duration"] = (stop - start).total_seconds() / 3600
            super(EventTrack, track).pan_gantt_write(values, seen)
        return True

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """Every location, also where nothing is yet. Who only reads tracks gets the ones in use."""
        locations = self.env["event.track.location"]
        if field_name != "location_id" or not locations.has_access("read"):
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        return [
            {"id": location.id, "name": location.name}
            for location in locations.search([])
        ]
