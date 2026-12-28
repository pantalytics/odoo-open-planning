# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from contextlib import contextmanager
from datetime import datetime

from freezegun import freeze_time

from odoo.tests import TransactionCase, new_test_user

from ..tools import to_utc

# A Wednesday. The week of the tests is the one after it: Monday 7 to Sunday 13 January 2030.
NOW = "2030-01-02 09:00:00"
TZ = "Europe/Amsterdam"


class PlanningCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        clock = freeze_time(NOW)
        clock.start()
        cls.addClassCleanup(clock.stop)
        cls.env = cls.env(
            context={**cls.env.context, "tracking_disable": True, "tz": TZ}
        )
        cls.company = cls.env["res.company"].create(
            {"name": "Plan Company", "email": "plan@example.com"}
        )
        cls.calendar = cls.env["resource.calendar"].create(
            {"name": "40 hours", "company_id": cls.company.id, "tz": TZ}
        )
        cls.company.resource_calendar_id = cls.calendar
        cls.bar, cls.kitchen = cls.env["pan.planning.role"].create(
            [{"name": "Bar"}, {"name": "Kitchen"}]
        )
        cls.planner = cls.make_user("planner", "pan_planning.group_planner")
        cls.env.user.write({"company_ids": [(4, cls.company.id)]})
        cls.env = cls.env(
            context={**cls.env.context, "allowed_company_ids": cls.company.ids}
        )
        cls.ann = cls.make_person("Ann", cls.bar)
        cls.bob = cls.make_person("Bob", cls.kitchen)
        cls.Shift = cls.env["pan.planning.shift"].with_user(cls.planner)

    @classmethod
    def make_user(cls, login, groups):
        return new_test_user(
            cls.env,
            f"plan_{login}",
            groups=groups,
            name=login.title(),
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
            tz=TZ,
            email=f"{login}@example.com",
        )

    @classmethod
    def make_person(cls, name, role=None, user=True, **values):
        """An employee with a user, and their resource."""
        user = (
            cls.make_user(name.lower(), "base.group_user")
            if user
            else cls.env["res.users"]
        )
        employee = cls.env["hr.employee"].create(
            {
                "name": name,
                "user_id": user.id,
                "work_email": f"{name.lower()}@example.com",
                "company_id": cls.company.id,
                "resource_calendar_id": cls.calendar.id,
                "tz": TZ,
                **values,
            }
        )
        resource = employee.resource_id
        resource.tz = TZ
        resource.pan_role_ids = role
        return resource

    @classmethod
    def at(cls, wall, tz=TZ):
        """2030-01-07 09:00 on the wall, as the database has it."""
        return to_utc(datetime.fromisoformat(wall), tz)

    def shift(self, resource, start, stop, **values):
        """A shift by the clock on the wall; ``stop`` may leave out the day."""
        stop = stop if "-" in stop else f"{start[:10]} {stop}"
        return self.Shift.create(
            {
                "resource_id": resource.id if resource else False,
                "company_id": self.company.id,
                "start": self.at(start),
                "stop": self.at(stop),
                **values,
            }
        )

    def published(self, *args, **values):
        shift = self.shift(*args, **values)
        shift._publish()
        return shift

    def seen(self, person, shifts=None):
        """The schedule as a person sees it, or what they are shown as these shifts."""
        user = person.user_id if person._name == "resource.resource" else person
        schedule = self.env["pan.planning.schedule"].with_user(user)
        return (
            schedule.browse([shift.id * 2 for shift in shifts]) if shifts else schedule
        )

    def leave(self, resource, start, stop, **values):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Dentist",
                "resource_id": resource.id if resource else False,
                "calendar_id": self.calendar.id,
                "company_id": self.company.id,
                "date_from": self.at(start),
                "date_to": self.at(stop),
                **values,
            }
        )

    @contextmanager
    def mails(self):
        """The mails made meanwhile, as a list that is filled at the end."""
        before = self.env["mail.mail"].sudo().search([])
        found = []
        yield found
        found.extend(self.env["mail.mail"].sudo().search([]) - before)
