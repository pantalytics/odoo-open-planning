# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

import pytz

from odoo.addons.pan_web_gantt_resource.tools import aware, naive

# How far past a moment to look for work, a bit further every time. What does not fit in three years does not fit.
AHEAD = [timedelta(days=days) for days in (62, 366, 3 * 366)]


class WorkTimes:
    """When the people of many tasks work, read once for all of them. Moments are UTC without a zone."""

    def __init__(self, resources, start):
        """:param resources: ``{key: resource}``; several keys may have the same one, and one may stand for a company"""
        self.resources = resources
        self.stop = start
        self.times = {resource.id: [] for resource in resources.values()}

    def _read(self, stop):
        """Know the hours of everybody until ``stop``, and some more, as the next one asks for a bit later."""
        if stop <= self.stop:
            return
        stop = max(stop, self.stop + AHEAD[0])
        every = {resource.id: resource for resource in self.resources.values()}
        # One that stands for a company is not in the database, and goes by itself.
        groups = [resource for id_, resource in every.items() if not id_]
        if real := [resource for id_, resource in every.items() if id_]:
            groups.append(real[0].concat(*real))
        for group in groups:
            for id_, times in group._pan_get_times(self.stop, stop).items():
                self.times[id_] += times
        self.stop = stop

    def _walk(self, key, start):
        """The hours of somebody from a moment on, for three years at most."""
        times = self.times[self.resources[key].id]
        index = 0
        for ahead in AHEAD:
            self._read(start + ahead)
            while index < len(times):
                first, last = times[index]
                index += 1
                if last > start:
                    yield max(first, start), last

    def _get_length(self, key, start, stop):
        """How long somebody works between two moments."""
        self._read(stop)
        return sum(
            (
                min(last, stop) - max(first, start)
                for first, last in self.times[self.resources[key].id]
                if first < stop and last > start
            ),
            timedelta(),
        )

    def _get_first(self, keys, start):
        """The first moment on which all of them work, or one of them when they never do together."""
        firsts = [next(self._walk(key, start))[0] for key in keys]
        moment, limit = max(firsts), start + AHEAD[0]
        while moment < limit:
            following = max(next(self._walk(key, moment), (limit,))[0] for key in keys)
            if following == moment:
                return moment
            moment = following
        return min(firsts)

    def _get_stop(self, key, start, length):
        """When somebody who starts then has worked this long, or None."""
        for first, last in self._walk(key, start):
            if last - first >= length:
                return first + length
            length -= last - first
        return None

    def move(self, keys, start, stop, after):
        """The start and the stop of a piece of work that moves to after a moment and stays as long, counted in the
        hours each of its people works. What was planned in nobody's hours stays as long on the clock.

        :param stop: a false value for work without an end
        :return: ``(start, stop)``, or None when nobody has hours to do it in
        """
        keys = [key for key in keys if next(self._walk(key, after), None)]
        if not keys:
            return None
        first = self._get_first(keys, after)
        if not stop:
            return first, False
        lengths = {key: self._get_length(key, start, stop) for key in keys}
        if any(lengths.values()):
            stops = [
                self._get_stop(key, first, length)
                for key, length in lengths.items()
                if length
            ]
            if None in stops:
                return None
            last = max(stops)
        else:
            last = self._get_same_length(keys[0], start, stop, first)
        # Work that ends on a day off can be done before it. Nothing goes backwards.
        return first, max(last, stop)

    def _get_same_length(self, key, start, stop, first):
        tz = pytz.timezone(self.resources[key].tz or "UTC")

        def wall(moment):
            return aware(moment).astimezone(tz).replace(tzinfo=None)

        return naive(tz.localize(wall(first) + (wall(stop) - wall(start))))
