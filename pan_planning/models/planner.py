# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.tools.mail import plaintext2html

from ..tools import get_times


class PlanningShift(models.Model):
    """Who else hears what an employee did with a shift: a colleague by mail, the planner in Odoo."""

    _inherit = "pan.planning.shift"

    def _get_planners(self):
        """Whose shift it is to plan: who made it or its repeat, else who last published, else every planner."""
        self.ensure_one()
        group = self.env.ref("pan_planning.group_planner")
        last = self.env["pan.planning.sending"].search(
            [("company_id", "=", self.company_id.id)], limit=1
        )
        for user in (self.create_uid, self.repeat_id.create_uid, last.create_uid):
            if (
                user.active
                and group in user.all_group_ids
                and self.company_id in user.company_ids
            ):
                return user
        return group.all_user_ids.filtered(
            lambda user: user.active and self.company_id in user.company_ids
        )

    def _tell_planner(self, what, person):
        """Tell the planner in Odoo, or by mail for who has notifications by mail."""
        self.ensure_one()
        for user in self._get_planners():
            shift = self.with_context(lang=user.lang)
            tz = user.tz or self._get_tz()
            values = {
                "name": person.name,
                "times": get_times(shift.env, self.start, self.stop, tz, user.lang),
            }
            text = {
                "take": shift.env._("%(name)s took the shift of %(times)s", **values),
                "swap": shift.env._(
                    "%(name)s asks to swap the shift of %(times)s", **values
                ),
                "give_back": shift.env._(
                    "%(name)s gave back the shift of %(times)s", **values
                ),
            }[what]
            self._notify_planner(user, text, person._pan_get_partner(self.company_id))

    def _notify_planner(self, user, text, author=None):
        """With the shift to open. Who does it themselves is not told."""
        self.ensure_one()
        author = author or self.env.user.partner_id
        if user.partner_id != author:
            self.env["mail.thread"].with_context(lang=user.lang).message_notify(
                subject=text,
                body=plaintext2html(text),
                partner_ids=user.partner_id.ids,
                author_id=author.id,
                email_from=self.company_id.email_formatted
                or self.env.user.email_formatted,
                model=self._name,
                res_id=self.id,
                # In the queue, as every mail of this app.
                force_send=False,
            )

    def _mail_taken(self, giver, taker):
        email = giver._pan_get_email()
        if not email:
            return
        lang = giver._pan_get_lang(self.company_id)
        shift = self.with_context(lang=lang)
        sending = (
            self.env["pan.planning.sending"]
            .with_context(lang=lang)
            .with_company(self.company_id)
        )
        times = get_times(shift.env, self.start, self.stop, giver.tz, lang)
        subject = shift.env._(
            "%(name)s takes your shift of %(times)s", name=taker.name, times=times
        )
        details = ", ".join(shift._get_mail_details(shift))
        line = {"times": times, "role": details, "note": False}
        body = self.env["ir.qweb"]._render(
            "pan_planning.mail_schedule",
            {
                "name": giver.name,
                "company": self.company_id,
                "sections": [(shift.env._("Taken by %s", taker.name), [line])],
                "note": False,
                "url": giver._pan_get_schedule_url(self.company_id),
            },
            lang=lang,
        )
        sending._send_mail(email, subject, body)
