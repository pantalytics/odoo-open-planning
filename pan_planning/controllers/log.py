# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
import re

SECRET = re.compile(r"(/planning/(?:calendar/)?)[A-Za-z0-9_-]{40,60}")


class HideToken(logging.Filter):
    """The path of a link and of a calendar feed is its password. Odoo writes every path it serves in its log, and
    who reads the log is not who may read the schedule."""

    def filter(self, record):
        def hide(value):
            return SECRET.sub(r"\1***", value) if isinstance(value, str) else value

        record.msg = hide(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(hide(value) for value in record.args)
        return True


# The path of a request, and the path of a form that was refused.
for name in ("werkzeug", "odoo.http"):
    logger = logging.getLogger(name)
    if not any(type(old).__name__ == "HideToken" for old in logger.filters):
        logger.addFilter(HideToken())
