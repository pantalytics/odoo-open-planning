# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Moments are UTC without a zone in the database; calendars want one."""

import pytz


def aware(moment):
    return pytz.utc.localize(moment)


def naive(moment):
    return moment.astimezone(pytz.utc).replace(tzinfo=None)


def hours(delta):
    return delta.total_seconds() / 3600
