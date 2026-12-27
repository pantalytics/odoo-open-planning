# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import format_date, format_duration

from ..tools import get_times, to_local


class PlanningShift(models.Model):
    """Publishing: the shifts become visible, and everybody they are about gets one mail."""

    _inherit = "pan.planning.shift"

    def action_publish(self):
        """From the timeline or the list: ask for the period first."""
        context = self.env.context
        values = {}
        if self:
            values["default_shift_ids"] = [fields.Command.set(self.ids)]
        elif context.get("pan_gantt_first_day"):
            values = {
                "default_first_day": context["pan_gantt_first_day"],
                "default_last_day": context["pan_gantt_last_day"],
                "default_domain": context.get("pan_gantt_domain"),
            }
        self.check_access("write")
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Publish"),
            "res_model": "pan.planning.publish",
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
            "context": values,
        }

    def _publish(
        self, cancelled=None, note=False, include_open=False, period=(False, False)
    ):
        """Publish what is a draft or was changed, and send it.

        Somebody else who does the same at the same moment is waited for, and then there is nothing left to do.

        :return: the sendings, one per company; none when there was nothing to publish
        """
        self.check_access("write")
        self._claim()
        cancelled = (cancelled or self.env["pan.planning.cancelled"]).exists()
        if cancelled:
            # As with the shifts: only one of two can have them.
            self.env.cr.execute(
                "SELECT id FROM pan_planning_cancelled WHERE id IN %s ORDER BY id FOR UPDATE",
                [tuple(cancelled.ids)],
            )
        shifts = self.filtered(lambda shift: shift.state == "draft" or shift.to_resend)
        sendings = self.env["pan.planning.sending"]
        for company in (shifts | self.browse()).company_id | cancelled.company_id:
            mine = shifts.filtered(
                lambda shift, company=company: shift.company_id == company
            )
            gone = cancelled.filtered(
                lambda row, company=company: row.company_id == company
            )
            sendings |= mine.with_company(company)._publish_company(
                company, gone, note, include_open, period
            )
        return sendings

    def _get_news(self, cancelled=()):
        """What people have to hear when these shifts are published: ``{resource: {"new": [shift], "changed": [shift],
        "cancelled": [(start, stop, role)], "told": {shift: values}}}``, the last one with how a changed shift was.

        What is over is no news, nor is what is as it was sent. Who left hears nothing.
        """
        now = fields.Datetime.now()
        told, as_sent = self._get_told(), self._filter_as_sent()
        news = defaultdict(
            lambda: {"new": [], "changed": [], "cancelled": [], "told": {}}
        )
        gone = [
            (row.resource_id, row.start, row.stop, row.role_id) for row in cancelled
        ]
        for shift in self.sorted("start"):
            old = told.get(shift)
            before = shift.resource_id.browse(old and old["resource_id"].id)
            resource = shift.resource_id
            if before and before == resource:
                # Marked and still the same is one that came from elsewhere: what was sent is not known.
                is_same = shift in as_sent and not shift.to_resend
                if max(old["stop"], shift.stop) > now and not is_same:
                    news[resource]["changed"].append(shift)
                    news[resource]["told"][shift] = old
                continue
            if before:
                gone.append((before, old["start"], old["stop"], old["role_id"]))
            if resource and shift.stop > now:
                news[resource]["new"].append(shift)
        for resource, start, stop, role in gone:
            if resource.active and stop > now:
                news[resource]["cancelled"].append((start, stop, role))
        return news

    @api.model
    def _get_mail_details(self, values):
        """What a mail says of a shift, besides when and the note. ``values`` is a shift, or how it was. A module that
        shows employees more adds it here."""
        return [values["role_id"].name] if values["role_id"] else []

    def _publish_company(self, company, cancelled, note, include_open, period):
        now = fields.Datetime.now()
        news = self._get_news(cancelled)
        open_shifts = (
            self.filtered(lambda shift: not shift.resource_id and shift.stop > now)
            if include_open
            else self.browse()
        )
        for resource in open_shifts._get_candidates(company):
            news[resource]
        self._write_shifts({"state": "published", "to_resend": False})
        sending = (
            self.env["pan.planning.sending"]
            .sudo()
            .create(
                {
                    "company_id": company.id,
                    "first_day": period[0],
                    "last_day": period[1],
                    "include_open": include_open,
                    "note": note,
                    "shift_count": len(self),
                }
            )
        )
        lines = []
        for resource, items in news.items():
            # A machine has a schedule, but reads no mail.
            if resource.resource_type != "user":
                continue
            fitting = open_shifts.filtered(
                lambda shift, resource=resource: shift._fits(resource)
            )
            email = resource._pan_get_email()
            if email:
                sending._mail(resource, email, items, fitting)
            lines.append(
                {
                    "sending_id": sending.id,
                    "resource_id": resource.id,
                    "email": email,
                    "is_mailed": bool(email),
                    "new_count": len(items["new"]),
                    "changed_count": len(items["changed"]),
                    "cancelled_count": len(items["cancelled"]),
                }
            )
        self.env["pan.planning.sending.line"].sudo().create(lines)
        cancelled.sudo().unlink()
        return sending.sudo(False)

    def _get_candidates(self, company):
        """The employees who could take one of these open shifts: with a user, or by their link."""
        if not self:
            return self.env["resource.resource"]
        settings = company.sudo()
        by_link = settings.pan_planning_links and settings.pan_planning_link_act
        people = (
            self.env["resource.resource"]
            .sudo()
            .search(
                [
                    ("resource_type", "=", "user"),
                    ("company_id", "=", company.id),
                    *(["|", ("employee_id", "!=", False)] if by_link else []),
                    ("user_id", "!=", False),
                ]
            )
        )
        return people.filtered(
            lambda person: any(shift._fits(person) for shift in self)
        ).sudo(False)

    def _get_all_candidates(self):
        """Who gets the mail about these open shifts, whatever their company; what is over is offered to nobody."""
        now = fields.Datetime.now()
        coming = self.filtered(lambda shift: shift.stop > now)
        return self.env["resource.resource"].union(
            *(
                shifts._get_candidates(company)
                for company, shifts in coming.grouped("company_id").items()
            )
        )

    def _fits(self, resource):
        """Whether the role of an open shift is one the person has. Without a role, on either side, everything fits."""
        self.ensure_one()
        roles = resource.sudo().pan_role_ids
        return not self.role_id or not roles or self.role_id in roles


class ResourceResource(models.Model):
    _inherit = "resource.resource"

    def _pan_get_email(self):
        self.ensure_one()
        resource = self.sudo()
        return (
            resource.with_context(active_test=False).employee_id[:1].work_email
            or resource.user_id.email
            or False
        )

    def _pan_get_partner(self, company):
        """In whose name Odoo tells what somebody did."""
        self.ensure_one()
        resource = self.sudo()
        return (
            resource.user_id.partner_id
            or resource.with_context(active_test=False).employee_id[:1].work_contact_id
            or company.sudo().partner_id
        )

    def _pan_get_lang(self, company):
        """The language to write somebody in."""
        self.ensure_one()
        resource = self.sudo()
        return (
            resource.user_id.lang
            or resource.with_context(active_test=False).employee_id[:1].lang
            or company.sudo().partner_id.lang
            or self.env.user.lang
            or "en_US"
        )


class PlanningSending(models.Model):
    _inherit = "pan.planning.sending"

    def _mail(self, resource, email, items, open_shifts):
        """One mail with everything there is to tell, in the language and by the clock of who gets it."""
        self.ensure_one()
        lang = resource._pan_get_lang(self.company_id)
        tz = resource.tz or "UTC"
        self = self.with_context(lang=lang)

        def line(shift):
            shift = shift.sudo().with_context(lang=lang)
            return {
                "times": get_times(self.env, shift.start, shift.stop, tz, lang),
                "role": ", ".join(shift._get_mail_details(shift)),
                "note": shift.note,
            }

        def changed_line(shift):
            """With what it was, of what is not the same."""
            now, old = line(shift), dict(items["told"][shift])
            for name, value in old.items():
                if isinstance(value, models.BaseModel):
                    old[name] = value.with_context(lang=lang)
            details = ", ".join(self.env["pan.planning.shift"]._get_mail_details(old))
            was = []
            if (old["start"], old["stop"]) != (shift.start, shift.stop):
                was.append(get_times(self.env, old["start"], old["stop"], tz, lang))
            elif round(old["allocated_hours"], 2) != round(shift.allocated_hours, 2):
                hours = [
                    self.env._("%s hours", format_duration(value))
                    for value in (old["allocated_hours"], shift.allocated_hours)
                ]
                was.append(hours[0])
                now["times"] += f" ({hours[1]})"
            if details != now["role"]:
                was.append(details or self.env._("No role"))
            if (old["note"] or "") != (shift.note or ""):
                was.append(old["note"] or self.env._("No note"))
            return {**now, "was": ", ".join(was)}

        def cancelled_line(start, stop, role):
            return {
                "times": get_times(self.env, start, stop, tz, lang),
                "role": role.with_context(lang=lang).name,
                "note": False,
            }

        last = max(
            (shift.stop for shift in [*items["new"], *items["changed"], *open_shifts]),
            default=None,
        )
        url = resource._pan_get_schedule_url(
            self.company_id, last and to_local(last, tz).date()
        )
        sections = [
            (self.env._("New"), [line(shift) for shift in items["new"]]),
            (
                self.env._("Changed"),
                [changed_line(shift) for shift in items["changed"]],
            ),
            (
                self.env._("Cancelled"),
                [
                    cancelled_line(*row)
                    for row in sorted(items["cancelled"], key=lambda r: r[0])
                ],
            ),
            (self.env._("Open Shifts"), [line(shift) for shift in open_shifts]),
        ]
        body = self.env["ir.qweb"]._render(
            "pan_planning.mail_schedule",
            {
                "name": resource.name,
                "company": self.company_id,
                "sections": [section for section in sections if section[1]],
                "note": self.note,
                "url": url,
            },
            lang=lang,
        )
        subject = self.env._("Your schedule")
        if self.first_day and self.last_day:
            days = (
                format_date(self.env, day, lang_code=lang)
                for day in (self.first_day, self.last_day)
            )
            subject = self.env._(
                "Your schedule, %(first)s to %(last)s",
                **dict(zip(("first", "last"), days, strict=True)),
            )
        self._send_mail(email, subject, body)

    @api.model
    def _send_mail(self, email, subject, body):
        """In the queue, so that a mail server that is slow or down does not stop anything."""
        company, user = self.company_id or self.env.company, self.env.user
        # Who does something with a link is nobody to answer.
        sender = not user._is_public() and user.email_formatted
        self.env["mail.mail"].sudo().create(
            {
                "subject": subject,
                "body_html": body,
                "email_to": email,
                "email_from": company.email_formatted or sender,
                "reply_to": sender or company.email_formatted,
                "auto_delete": True,
            }
        )
