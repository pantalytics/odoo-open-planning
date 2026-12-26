# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import format_date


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

    def _publish_company(self, company, cancelled, note, include_open, period):
        now = fields.Datetime.now()
        # Per person what is new, changed and gone. What is over is published, but no news.
        news = defaultdict(lambda: {"new": [], "changed": [], "cancelled": []})
        for shift in self.sorted("start"):
            told = shift.sent_resource_id
            if told and told != shift.resource_id and shift.sent_stop > now:
                news[told]["cancelled"].append(
                    (shift.sent_start, shift.sent_stop, shift.role_id)
                )
            if shift.resource_id and shift.stop > now:
                news[shift.resource_id][
                    "changed" if told == shift.resource_id else "new"
                ].append(shift)
        for row in cancelled:
            if row.stop > now:
                news[row.resource_id]["cancelled"].append(
                    (row.start, row.stop, row.role_id)
                )
        open_shifts = (
            self.filtered(lambda shift: not shift.resource_id and shift.stop > now)
            if include_open
            else self.browse()
        )
        for resource in open_shifts._get_candidates(company):
            news[resource]
        for shift in self:
            shift._write_shifts(
                {
                    "state": "published",
                    "to_resend": False,
                    "sent_resource_id": shift.resource_id.id,
                    "sent_start": shift.start,
                    "sent_stop": shift.stop,
                }
            )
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
        """The employees with a user who could take one of these open shifts."""
        if not self:
            return self.env["resource.resource"]
        people = (
            self.env["resource.resource"]
            .sudo()
            .search(
                [
                    ("resource_type", "=", "user"),
                    ("user_id", "!=", False),
                    ("company_id", "=", company.id),
                ]
            )
        )
        return people.filtered(
            lambda person: any(shift._fits(person) for shift in self)
        ).sudo(False)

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


class PlanningSending(models.Model):
    _inherit = "pan.planning.sending"

    def _mail(self, resource, email, items, open_shifts):
        """One mail with everything there is to tell, in the language and by the clock of who gets it."""
        self.ensure_one()
        user = resource.sudo().user_id
        lang = (
            user.lang
            or self.company_id.partner_id.lang
            or self.env.user.lang
            or "en_US"
        )
        tz = resource.tz or "UTC"
        self = self.with_context(lang=lang)
        shift_model = self.env["pan.planning.shift"]

        def line(shift):
            shift = shift.sudo().with_context(lang=lang)
            return {
                "times": shift._get_times(tz, lang),
                "role": shift.role_id.name,
                "note": shift.note,
            }

        def cancelled_line(start, stop, role):
            shift = shift_model.new({"start": start, "stop": stop})
            return {
                "times": shift._get_times(tz, lang),
                "role": role.with_context(lang=lang).name,
                "note": False,
            }

        base_url = self.get_base_url()
        if user:
            url = f"{base_url}/odoo/my-schedule"
        else:
            link = (
                self.env["pan.planning.link"]
                .sudo()
                .search([("resource_id", "=", resource.id)])
            )
            url = link.filtered(lambda link: link.state == "open")[:1].url
        sections = [
            (self.env._("New"), [line(shift) for shift in items["new"]]),
            (self.env._("Changed"), [line(shift) for shift in items["changed"]]),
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
        company = self.company_id or self.env.company
        self.env["mail.mail"].sudo().create(
            {
                "subject": subject,
                "body_html": body,
                "email_to": email,
                "email_from": company.email_formatted or self.env.user.email_formatted,
                "reply_to": self.env.user.email_formatted or company.email_formatted,
                "auto_delete": True,
            }
        )
