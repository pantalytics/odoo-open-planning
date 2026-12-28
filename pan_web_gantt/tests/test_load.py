# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

PERIOD = {
    "start": "2030-01-06 23:00:00",
    "stop": "2030-01-13 23:00:00",
    "first_day": "2030-01-07",
    "last_day": "2030-01-13",
}


@tagged("post_install", "-at_install")
class TestLoad(TransactionCase):
    """pan_gantt_load, on scheduled actions: they have two moments and a user."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, "gantt_user", groups="base.group_user", name="Gantt User"
        )
        cls.Cron = cls.env["ir.cron"]

    def cron(self, start, stop, **values):
        return self.Cron.create(
            {
                "name": f"{start} {stop}",
                "model_id": self.env.ref("base.model_res_partner").id,
                "state": "code",
                "user_id": self.user.id,
                "lastcall": start,
                "nextcall": stop,
                **values,
            }
        )

    def load(self, group_by=("user_id",), model=None, domain=(), **kwargs):
        model = self.Cron if model is None else model
        return model.pan_gantt_load(
            list(domain),
            ["name", "user_id"],
            "lastcall",
            "nextcall",
            list(group_by),
            PERIOD,
            **kwargs,
        )

    def test_only_what_is_in_the_period(self):
        inside = self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        before = self.cron("2030-01-01 08:00:00", "2030-01-06 23:00:00")
        after = self.cron("2030-01-13 23:00:00", "2030-01-14 10:00:00")
        over = self.cron("2030-01-01 08:00:00", "2030-02-01 10:00:00")
        moment = self.cron("2030-01-09 08:00:00", "2030-01-09 08:00:00")
        found = {record["id"] for record in self.load()["records"]}
        self.assertTrue({inside.id, over.id, moment.id} <= found)
        self.assertFalse({before.id, after.id} & found)

    def test_the_domain_and_the_limit(self):
        crons = self.Cron.union(
            *(
                self.cron(f"2030-01-08 0{n}:00:00", "2030-01-08 10:00:00")
                for n in range(4)
            )
        )
        domain = [("id", "in", crons.ids)]
        self.assertEqual(self.load(domain=domain)["count"], 4)
        result = self.load(domain=domain, limit=3)
        self.assertEqual([record["id"] for record in result["records"]], crons.ids[:3])
        self.assertEqual(result["count"], 4)

    def test_rows_follow_group_expand(self):
        self.assertIsNone(self.load()["rows"])
        field = self.Cron._fields["user_id"]
        self.patch(
            field,
            "group_expand",
            lambda model, users, domain: users.browse(self.user.id),
        )
        self.assertEqual(
            self.load()["rows"], [{"id": self.user.id, "name": "Gantt User"}]
        )
        self.assertIsNone(
            self.load(["state", "user_id"])["rows"], "of two levels the records decide"
        )

    def test_info_is_asked_for_every_row_with_the_period(self):
        asked = []

        def row_info(model, field_name, values, start, stop):
            asked.append(
                (
                    field_name,
                    values,
                    str(start),
                    str(stop),
                    model.env.context.get("pan_gantt_start"),
                )
            )
            return {self.user.id: {"capacity": 8}}

        self.patch(type(self.Cron), "_pan_gantt_row_info", row_info)
        self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        info = self.load(domain=Domain("user_id", "=", self.user.id))["info"]
        self.assertEqual(info, {self.user.id: {"capacity": 8}})
        self.assertEqual(
            asked,
            [("user_id", self.user, PERIOD["start"], PERIOD["stop"], PERIOD["start"])],
        )

    def test_names_of_many2many_groups(self):
        partner = self.env["res.partner"].create(
            {"name": "Tagged", "category_id": [(0, 0, {"name": "Red"})]}
        )
        result = self.env["res.partner"].pan_gantt_load(
            [("id", "=", partner.id)],
            ["name", "category_id"],
            "create_date",
            "write_date",
            ["category_id"],
            {
                "start": "2000-01-01 00:00:00",
                "stop": "2100-01-01 00:00:00",
                "first_day": "",
                "last_day": "",
            },
        )
        self.assertEqual(
            result["names"], {"category_id": {partner.category_id.id: "Red"}}
        )

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_rights_are_those_of_the_reader(self):
        with self.assertRaises(AccessError):
            self.load(model=self.Cron.with_user(self.user))
        partners = self.env["res.partner"].with_user(self.user)
        self.patch(partners._fields["ref"], "groups", "base.group_system")
        with self.assertRaises(AccessError):
            partners.pan_gantt_load(
                [], ["ref"], "create_date", "write_date", [], PERIOD
            )

    def test_the_quick_read_gives_what_read_gives(self):
        crons = self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00") + self.cron(
            "2030-01-09 08:00:00", "2030-01-09 09:00:00"
        )
        names = [
            "display_name",
            "user_id",
            "lastcall",
            "nextcall",
            "active",
            "model_id",
        ]
        self.assertEqual(crons._pan_gantt_read(names), crons.read(names))
        partners = self.env["res.partner"].search([], limit=20)
        names = ["name", "category_id", "child_ids", "country_id", "tz_offset", "id"]
        self.assertEqual(partners._pan_gantt_read(names), partners.read(names))
        # What the reader may not see in a many2many is not in it.
        users = self.env["res.users"].search([]).with_user(self.user)
        self.env.invalidate_all()
        names = ["name", "company_ids", "partner_id"]
        self.assertEqual(users._pan_gantt_read(names), users.read(names))

    def test_a_group_that_is_not_among_the_fields(self):
        self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        data = self.Cron.pan_gantt_load(
            [], ["name"], "lastcall", "nextcall", ["user_id"], PERIOD
        )
        self.assertEqual(data["records"][0]["user_id"][0], self.user.id)

    def test_the_quick_read_checks_the_rights_on_fields(self):
        partner = self.user.partner_id.with_user(self.user)
        self.assertTrue(partner._pan_gantt_read(["name", "ref"]))
        self.patch(self.registry["res.partner"].ref, "groups", "base.group_system")
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            partner._pan_gantt_read(["name", "ref"])
        with self.assertRaises(AccessError):
            partner.browse()._pan_gantt_read(["name", "ref"])

    def test_dates_have_to_be_dates(self):
        with self.assertRaises(ValidationError):
            self.Cron.pan_gantt_load([], ["name"], "name", "nextcall", [], PERIOD)
        with self.assertRaises(ValidationError):
            self.Cron.pan_gantt_load([], ["name"], "nope", "nextcall", [], PERIOD)

    def test_a_drag_on_an_old_screen_is_refused(self):
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        seen = {
            "lastcall": "2030-01-08 08:00:00",
            "nextcall": "2030-01-08 10:00:00",
            "user_id": self.user.id,
        }
        cron.pan_gantt_write({"nextcall": "2030-01-08 11:00:00"}, seen)
        self.assertEqual(str(cron.nextcall), "2030-01-08 11:00:00")
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            cron.pan_gantt_write({"nextcall": "2030-01-08 12:00:00"}, seen)
        seen["nextcall"] = "2030-01-08 11:00:00"
        cron.user_id = self.env.user
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            cron.pan_gantt_write({"nextcall": "2030-01-08 12:00:00"}, seen)
        self.assertEqual(str(cron.nextcall), "2030-01-08 11:00:00")

    def test_several_at_once_or_none(self):
        days = [f"2030-01-0{day}" for day in (7, 8, 9)]
        crons = [self.cron(f"{day} 08:00:00", f"{day} 10:00:00") for day in days]
        moves = [
            [
                cron.id,
                {"nextcall": f"{day} 11:00:00"},
                {"nextcall": f"{day} 10:00:00"},
            ]
            for cron, day in zip(crons, days, strict=True)
        ]
        question = {"message": "2 start too early", "method": "toggle_active"}
        asked = []

        def after(records, vals):
            asked.append((records.ids, list(vals)))
            return question

        self.patch(self.registry["ir.cron"], "_pan_gantt_after", after)
        # One that somebody changed holds all of them, and is named.
        crons[1].nextcall = f"{days[1]} 12:00:00"
        with self.assertRaisesRegex(UserError, "Nothing is moved") as caught:
            self.Cron.pan_gantt_write_many(moves)
        self.assertIn(
            f"{crons[1].display_name}: Somebody changed", caught.exception.args[0]
        )
        self.assertNotIn(crons[0].display_name, caught.exception.args[0])
        self.assertEqual(str(crons[0].nextcall), f"{days[0]} 10:00:00")
        crons[1].nextcall = f"{days[1]} 10:00:00"
        # So does one that the model refuses, when others are written already.
        write = type(self.Cron).pan_gantt_write

        def refuse(cron, vals, seen):
            if cron.id == crons[2].id:
                raise UserError("Not this one")
            return write(cron, vals, seen)

        with (
            patch.object(self.registry["ir.cron"], "pan_gantt_write", refuse),
            self.assertRaisesRegex(UserError, "Not this one"),
            self.env.cr.savepoint(),
        ):
            self.Cron.pan_gantt_write_many(moves)
        self.env.invalidate_all()
        self.assertEqual(str(crons[0].nextcall), f"{days[0]} 10:00:00")
        self.assertFalse(asked)
        # One question for all of them.
        self.assertEqual(self.Cron.pan_gantt_write_many(moves), question)
        self.assertEqual(asked, [([cron.id for cron in crons], ["nextcall"])])
        self.assertEqual(
            [str(cron.nextcall) for cron in crons], [f"{day} 11:00:00" for day in days]
        )

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_several_need_the_right_to_write(self):
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        with self.assertRaises(AccessError):
            self.Cron.with_user(self.user).pan_gantt_write_many(
                [[cron.id, {"name": "x"}, {}]]
            )

    def test_what_a_screen_shows_of_empty_and_of_dates(self):
        partner = self.env["res.partner"].create({"name": "Somebody"})
        rate = self.env["res.currency.rate"].create(
            {
                "name": "2030-01-08",
                "currency_id": self.env.ref("base.XOF").id,
                "rate": 2,
            }
        )
        partner.pan_gantt_write({"name": "Else"}, {"user_id": False, "ref": False})
        rate.pan_gantt_write({"rate": 3}, {"name": "2030-01-08"})
        self.assertEqual((partner.name, rate.rate), ("Else", 3))

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_a_drag_needs_the_right_to_write(self):
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 10:00:00")
        with self.assertRaises(AccessError):
            cron.with_user(self.user).pan_gantt_write({"name": "x"}, {})

    def test_the_values_of_a_many2many_come_in_any_order(self):
        groups = self.env.ref("base.group_user") | self.env.ref("base.group_no_one")
        action = self.env["ir.actions.act_window"].create(
            {"name": "x", "res_model": "res.partner", "group_ids": groups.ids}
        )
        action.pan_gantt_write({"name": "y"}, {"group_ids": groups.ids[::-1]})
        action.pan_gantt_write({"name": "z"}, {"group_ids": groups.ids})
        self.assertEqual(action.name, "z")
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            action.pan_gantt_write({"name": "w"}, {"group_ids": groups.ids[:1]})

    def test_after_a_change_the_model_may_ask_a_question(self):
        times = {"lastcall": "2030-01-08 08:00:00", "nextcall": "2030-01-08 10:00:00"}
        cron = self.cron(times["lastcall"], times["nextcall"])
        self.assertIs(cron.pan_gantt_write({"priority": 1}, times), True)
        question = {"message": "2 start too early", "method": "toggle_active"}

        def after(record, vals):
            # It is written already.
            return vals.get("priority") == record.priority and question

        self.patch(self.registry["ir.cron"], "_pan_gantt_after", after)
        self.assertEqual(cron.pan_gantt_write({"priority": 2}, times), question)
        self.assertIs(cron.pan_gantt_write({"name": "x"}, times), True)
        cron.lastcall = False
        self.assertEqual(
            cron.pan_gantt_plan({**times, "priority": 3}, "lastcall", "nextcall"),
            question,
        )

    def test_split_shortens_one_and_makes_the_rest(self):
        times = {"lastcall": "2030-01-08 08:00:00", "nextcall": "2030-01-08 16:00:00"}
        noon = "2030-01-08 12:00:00"
        cron = self.cron(times["lastcall"], times["nextcall"], priority=3)
        cut = [{"nextcall": noon}, {"lastcall": noon}, times]
        # ir.cron does not copy its dates by itself: both are given.
        [new_id] = cron.pan_gantt_split(*cut)
        new = self.Cron.browse(new_id)
        self.assertEqual(
            [(str(job.lastcall), str(job.nextcall)) for job in cron | new],
            [(times["lastcall"], noon), (noon, times["nextcall"])],
        )
        self.assertEqual((new.priority, new.user_id), (3, self.user))
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            cron.pan_gantt_split(*cut)

    def test_split_only_between_start_and_end(self):
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 16:00:00")
        for moment in (
            "2030-01-08 08:00:00",
            "2030-01-08 16:00:00",
            "2030-01-09",
            False,
        ):
            with (
                self.subTest(moment),
                self.assertRaisesRegex(UserError, "between start and end"),
            ):
                cron.pan_gantt_split({"nextcall": moment}, {"lastcall": moment}, {})
        with self.assertRaises(ValidationError):
            cron.pan_gantt_split({"name": "x"}, {"lastcall": "2030-01-08 09:00:00"}, {})

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_split_needs_the_right_to_write_and_to_create(self):
        moment = "2030-01-08 12:00:00"
        cut = [{"nextcall": moment}, {"lastcall": moment}, {}]
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 16:00:00")
        with self.assertRaises(AccessError):
            cron.with_user(self.user).pan_gantt_split(*cut)
        self.env["ir.model.access"].create(
            {
                "name": "Changes jobs, makes none",
                "model_id": self.env.ref("base.model_ir_cron").id,
                "group_id": self.env.ref("base.group_user").id,
                "perm_read": True,
                "perm_write": True,
            }
        )
        with self.assertRaises(AccessError):
            cron.with_user(self.user).pan_gantt_split(*cut)

    def test_split_goes_through_the_hook(self):
        asked = []

        def split(record, first, second):
            asked.append((record, first, {k: str(v) for k, v in second.items()}))
            return record

        self.patch(self.registry["ir.cron"], "_pan_gantt_split", split)
        cron = self.cron("2030-01-08 08:00:00", "2030-01-08 16:00:00")
        moment = "2030-01-08 12:00:00"
        cron.pan_gantt_split({"nextcall": moment}, {"lastcall": moment}, {})
        second = {"lastcall": moment, "nextcall": "2030-01-08 16:00:00"}
        self.assertEqual(asked, [(cron, {"nextcall": moment}, second)])

    def test_a_record_that_got_a_time_meanwhile_is_not_planned_again(self):
        times = {"lastcall": "2030-01-08 08:00:00", "nextcall": "2030-01-08 10:00:00"}
        cron = self.cron(False, "2030-01-09 08:00:00")
        cron.pan_gantt_plan(times, "lastcall", "nextcall")
        self.assertEqual(str(cron.lastcall), "2030-01-08 08:00:00")
        self.assertEqual(str(cron.nextcall), "2030-01-08 10:00:00")
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            cron.pan_gantt_plan(
                {"lastcall": "2030-01-10 08:00:00"}, "lastcall", "nextcall"
            )
        self.assertEqual(str(cron.lastcall), "2030-01-08 08:00:00")
        with (
            mute_logger("odoo.addons.base.models.ir_model"),
            self.assertRaises(AccessError),
        ):
            cron.with_user(self.user).pan_gantt_plan(times, "lastcall", "nextcall")

    def test_marks_know_the_rows_and_the_period(self):
        asked = []

        def marks(model, group_by, domain, start, stop):
            asked.append((group_by, list(domain), str(start), str(stop)))
            return [{"at": "2030-01-08", "name": "Delivery"}]

        self.assertEqual(self.load()["marks"], [])
        self.patch(self.registry["ir.cron"], "_pan_gantt_marks", marks)
        result = self.load(domain=[("active", "=", True)])
        self.assertEqual(result["marks"], [{"at": "2030-01-08", "name": "Delivery"}])
        self.assertEqual(
            asked,
            [(["user_id"], [("active", "=", True)], PERIOD["start"], PERIOD["stop"])],
        )
