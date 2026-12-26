# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class PlanningShift(models.Model):
    """What an employee does with shifts. They have no right to write one: each of these checks who asks, and only
    ever acts for that person."""

    _inherit = "pan.planning.shift"

    can_take = fields.Boolean(compute="_compute_employee_can")
    can_swap = fields.Boolean(compute="_compute_employee_can")
    can_give_back = fields.Boolean(compute="_compute_employee_can")

    def _get_my_resource(self):
        """The resource of the user in the company of the shift."""
        self.ensure_one()
        resources = (
            self.env["resource.resource"]
            .sudo()
            .search(
                [
                    ("user_id", "=", self.env.uid),
                    ("resource_type", "=", "user"),
                    ("company_id", "=", self.company_id.id),
                ]
            )
        )
        return resources.filtered("employee_id")[:1] or resources[:1]

    @api.depends_context("uid")
    @api.depends(
        "state", "start", "resource_id", "role_id", "swap_requested", "company_id"
    )
    def _compute_employee_can(self):
        now = fields.Datetime.now()
        mine = {
            company: shifts[0]._get_my_resource()
            for company, shifts in self.grouped("company_id").items()
            if company
        }
        for shift in self:
            me, company = mine.get(shift.company_id), shift.company_id.sudo()
            is_mine = bool(me) and shift.resource_id == me
            is_coming = shift.state == "published" and shift.start and shift.start > now
            is_free = not shift.resource_id or shift.swap_requested
            shift.can_take = bool(
                me and is_coming and is_free and not is_mine and shift._fits(me)
            )
            in_time = is_coming and shift.start - now >= timedelta(
                days=max(company.pan_planning_change_days, 0)
            )
            shift.can_swap = bool(
                is_mine and in_time and company.pan_planning_change == "swap"
            )
            shift.can_give_back = bool(
                is_mine and in_time and company.pan_planning_change == "give_back"
            )

    def _check_mine(self, name):
        """Lock the shift and look again, as somebody else may have been first."""
        self.ensure_one()
        if not self.env.user._is_internal():
            raise AccessError(self.env._("Only employees have shifts."))
        if not self.has_access("read"):
            # Often one a colleague took a moment ago: say that, in words for people.
            raise AccessError(self.env._("This shift is not free any more."))
        self.sudo()._claim()
        return self[name]

    def action_take(self):
        """Take an open shift, or one a colleague wants to swap."""
        if not self._check_mine("can_take"):
            raise UserError(self.env._("This shift is not free any more."))
        me = self._get_my_resource()
        shift = self.sudo()
        # Two shifts taken in two tabs at once: the second one waits here, and sees the first.
        self.env.cr.execute(
            "UPDATE resource_resource SET id = id WHERE id = %s", [me.id]
        )
        others = shift.search(
            [
                ("resource_id", "=", me.id),
                ("start", "<", shift.stop),
                ("stop", ">", shift.start),
            ]
        )
        if (
            sum(others.mapped("allocated_percentage")) + shift.allocated_percentage
            > 100
        ):
            raise UserError(self.env._("You already have a shift then."))
        if me._pan_get_leaves(shift.start, shift.stop)[me.id]:
            raise UserError(self.env._("You are off then."))
        giver = shift.resource_id
        shift._write_shifts(
            {
                "resource_id": me.id,
                "role_id": shift.role_id.id,
                "swap_requested": False,
                # Who takes a shift knows about it; there is nothing to send.
                "to_resend": False,
                "sent_resource_id": me.id,
                "sent_start": shift.start,
                "sent_stop": shift.stop,
            }
        )
        if giver:
            shift._mail_taken(giver, me)
        return True

    def action_ask_swap(self):
        if not self._check_mine("can_swap"):
            raise UserError(self.env._("You cannot swap this shift any more."))
        self.sudo()._write_shifts({"swap_requested": True})
        return True

    def action_keep(self):
        """Take back the question to swap."""
        self._check_mine("can_swap")
        if not self.is_mine or not self.swap_requested:
            raise UserError(self.env._("This shift is not yours any more."))
        self.sudo()._write_shifts({"swap_requested": False})
        return True

    def action_give_back(self):
        if not self._check_mine("can_give_back"):
            raise UserError(self.env._("You cannot give back this shift any more."))
        self.sudo()._write_shifts(
            {
                "resource_id": False,
                "role_id": self.role_id.id,
                "to_resend": False,
                "sent_resource_id": False,
            }
        )
        return True

    def _mail_taken(self, giver, taker):
        email = giver._pan_get_email()
        if not email:
            return
        lang = giver.user_id.lang or self.env.user.lang
        shift = self.with_context(lang=lang)
        sending = (
            self.env["pan.planning.sending"]
            .with_context(lang=lang)
            .with_company(self.company_id)
        )
        times = shift._get_times(giver.tz, lang)
        subject = shift.env._(
            "%(name)s takes your shift of %(times)s", name=taker.name, times=times
        )
        line = {"times": times, "role": shift.role_id.name, "note": False}
        body = self.env["ir.qweb"]._render(
            "pan_planning.mail_schedule",
            {
                "name": giver.name,
                "company": self.company_id,
                "sections": [(shift.env._("Taken by %s", taker.name), [line])],
                "note": False,
                "url": f"{self.get_base_url()}/odoo/my-schedule",
            },
            lang=lang,
        )
        sending._send_mail(email, subject, body)
