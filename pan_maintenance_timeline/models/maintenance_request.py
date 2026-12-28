# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

MANAGER = "maintenance.group_equipment_manager"


def _get_domain_of(domain, field_name):
    """What a filter on requests asks of the records of one of its fields; other conditions do not hide anybody."""

    def translate(condition):
        name, __, path = condition.field_expr.partition(".")
        if name != field_name:
            return Domain.TRUE
        if not path:
            path = "name" if "like" in condition.operator else "id"
        return Domain(path, condition.operator, condition.value)

    return Domain(domain).map_conditions(translate)


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    pan_is_late = fields.Boolean(
        compute="_compute_pan_is_late", export_string_translation=False
    )

    @api.depends("schedule_end", "stage_id.done", "archive")
    def _compute_pan_is_late(self):
        now = fields.Datetime.now()
        for request in self:
            request.pan_is_late = (
                request.schedule_end
                and request.schedule_end < now
                and not request.stage_id.done
                and not request.archive
            )

    def _pan_check_open(self):
        """The plan of what is done or cancelled is history. A screen of before that does not know."""
        for request in self:
            if request.stage_id.done or request.archive:
                raise UserError(
                    self.env._(
                        "%s is done or cancelled and stays where it is.", request.name
                    )
                )

    def _pan_gantt_check_seen(self, seen):
        self._pan_check_open()
        return super()._pan_gantt_check_seen(seen)

    def _pan_gantt_plan(self, vals):
        self._pan_check_open()
        return super()._pan_gantt_plan(vals)

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """The members of the teams, also with nothing to do, unless the search is about somebody. Who is no Equipment
        Manager sees the technicians of their own requests."""
        if field_name != "user_id" or not self.env.user.has_group(MANAGER):
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        companies = Domain("company_ids", "in", self.env.companies.ids)
        if any(
            condition.field_expr.split(".")[0] == "user_id"
            for condition in Domain(domain).iter_conditions()
        ):
            users = self.env["res.users"].search(
                _get_domain_of(domain, "user_id") & companies
            )
        else:
            teams = self.env["maintenance.team"].search(
                _get_domain_of(domain, "maintenance_team_id")
            )
            users = teams.member_ids.sudo().filtered_domain(companies)
        rows = [
            {"id": user.id, "name": user.name}
            for user in users.sudo().sorted(lambda user: (user.name or "").lower())
        ]
        return [{"id": False, "name": self.env._("Unassigned")}, *rows]

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name != "user_id":
            return info
        times = values._pan_get_user_row_info(start, stop)
        for user in values:
            info[user.id] = {
                **info.get(user.id, {}),
                "image": f"/web/image/res.users/{user.id}/avatar_128",
                **times.get(user.id, {}),
            }
        return info
