# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Moments are UTC without a zone in the database. A shift is planned by the clock on the wall."""

from datetime import timedelta

import pytz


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


def aware(moment):
    return pytz.utc.localize(moment)


def naive(moment):
    return moment.astimezone(pytz.utc).replace(tzinfo=None)


def hours(delta):
    return delta.total_seconds() / 3600
