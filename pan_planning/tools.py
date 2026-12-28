# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Moments are UTC without a zone in the database. A shift is planned by the clock on the wall."""

from datetime import datetime, time, timedelta

import pytz

from odoo.addons.pan_web_gantt_resource.tools import aware, hours, naive  # noqa: F401
from odoo.tools import SQL, format_datetime, format_time

PLANNER = "pan_planning.group_planner"


def to_local(moment, tz):
    """The clock on the wall in ``tz`` at a UTC moment, both without a zone."""
    return pytz.utc.localize(moment).astimezone(pytz.timezone(tz)).replace(tzinfo=None)


def to_utc(wall, tz):
    """The UTC moment at which the clock in ``tz`` shows ``wall``.

    A time the clock skips in spring is an hour later, a time it shows twice in autumn is the first of the two.
    """
    zone = pytz.timezone(tz)
    try:
        moment = zone.localize(wall, is_dst=None)
    except pytz.NonExistentTimeError:
        moment = zone.localize(wall, is_dst=False)
    except pytz.AmbiguousTimeError:
        moment = zone.localize(wall, is_dst=True)
    return moment.astimezone(pytz.utc).replace(tzinfo=None)


def week_start(day):
    return day - timedelta(days=day.weekday())


def whole_weeks(start, stop):
    """The weeks a period is in, by any clock: where it is a day earlier or later than in UTC it can be another week."""
    day = timedelta(days=1)
    first, last = (
        datetime.combine(week_start(moment.date()), time.min)
        for moment in (start - day, stop + day)
    )
    return first - day, last + 8 * day


def take_turns(records):
    """Only one transaction at a time gets past this for a record. Who waited starts over and sees what the other did,
    as Odoo does with a request that the database cannot put in order. Linking to the record goes on meanwhile."""
    if records:
        records.env.cr.execute(
            SQL(
                "UPDATE %(table)s SET id = id WHERE id IN (SELECT id FROM %(table)s WHERE id IN %(ids)s ORDER BY id FOR NO KEY UPDATE)",
                table=SQL.identifier(records._table),
                ids=tuple(records.ids),
            )
        )


def get_times(env, start, stop, tz, lang_code=None):
    """When, in words: Monday 4 January, 9:00 - 17:00."""
    time = [
        format_time(env, moment, tz=tz, time_format="short", lang_code=lang_code)
        for moment in (start, stop)
    ]
    day, last = (
        format_datetime(
            env, moment, tz=tz, dt_format="EEEE d MMMM", lang_code=lang_code
        )
        for moment in (start, stop)
    )
    if to_local(stop, tz) - to_local(start, tz) < timedelta(days=1):
        return f"{day}, {time[0]} - {time[1]}"
    return f"{day}, {time[0]} - {last}, {time[1]}"
