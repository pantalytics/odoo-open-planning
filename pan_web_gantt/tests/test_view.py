# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

DATES = 'date_start="lastcall" date_stop="nextcall"'


@tagged("post_install", "-at_install")
class TestView(TransactionCase):
    def view(
        self,
        attributes=f'{DATES} default_group_by="user_id"',
        inside='<field name="name"/>',
    ):
        return self.env["ir.ui.view"].create(
            {
                "name": "gantt",
                "model": "ir.cron",
                "type": "pan_gantt",
                "arch": f"<pan_gantt {attributes}>{inside}</pan_gantt>",
            }
        )

    def assertRefused(self, message, *args):
        with (
            mute_logger("odoo.addons.base.models.ir_ui_view"),
            self.assertRaisesRegex(ValidationError, message),
        ):
            self.view(*args)

    def test_adds_the_fields_its_attributes_use(self):
        view = self.view(
            f'{DATES} default_group_by="user_id" label="state" dashed="priority &gt; 3" color="priority"'
        )
        arch = etree.fromstring(
            self.env["ir.cron"].get_view(view.id, "pan_gantt")["arch"]
        )
        fields = {
            node.get("name"): node.get("invisible") for node in arch.iter("field")
        }
        self.assertEqual(
            fields,
            {
                "name": None,
                "lastcall": "True",
                "nextcall": "True",
                "user_id": "True",
                "state": "True",
                "priority": "True",
            },
        )

    def test_names_of_fields_are_not_for_translators(self):
        """Odoo translates an attribute named label, whatever the view; a translated name is no field any more."""
        view = self.view(
            f'{DATES} string="Jobs" default_group_by="user_id" label_fields="user_id,name" color="priority"'
            ' ask="state" ask_if="active" fixed_rows="1"'
        )
        terms = view._fields["arch_db"].get_trans_terms(view.arch_db)
        self.assertEqual(terms, ["Jobs"])

    def test_label_is_the_old_name_of_label_fields(self):
        for attribute in ("label", "label_fields"):
            with self.subTest(attribute):
                self.view(f'{DATES} default_group_by="user_id" {attribute}="state"')
                self.assertRefused(
                    "nothing",
                    f'{DATES} default_group_by="user_id" {attribute}="nothing"',
                )

    def test_an_action_can_open_it(self):
        self.view()
        action = self.env["ir.actions.act_window"].create(
            {"name": "Gantt", "res_model": "ir.cron", "view_mode": "pan_gantt,list"}
        )
        self.assertEqual(action.views, [(False, "pan_gantt"), (False, "list")])
        views = self.env["ir.cron"].get_views([(False, "pan_gantt")])["views"]
        self.assertIn("<pan_gantt", views["pan_gantt"]["arch"])

    def test_a_date_that_is_not_stored(self):
        """It has no column to search and sort on, also when the field can be searched."""
        self.patch(self.env["ir.cron"]._fields["nextcall"], "store", False)
        self.assertRefused(
            "nextcall is not stored", f'{DATES} default_group_by="user_id"'
        )
        with self.assertRaisesRegex(ValidationError, "nextcall is not stored"):
            self.env["ir.cron"].pan_gantt_load(
                [], ["name"], "lastcall", "nextcall", [], {}
            )

    def test_the_scales_there_are(self):
        self.view(
            f'{DATES} default_group_by="user_id" default_scale="quarter"'
            ' scales="day,week,month,quarter,year,period"'
        )

    def test_a_line_to_write_needs_one_to_show(self):
        view = {"name": "gantt", "model": "res.partner", "type": "pan_gantt"}
        arch = (
            '<pan_gantt date_start="create_date" date_stop="write_date"'
            ' default_group_by="user_id" edit_depends="parent_id"%s/>'
        )
        self.env["ir.ui.view"].create(
            {**view, "arch": arch % ' depends_on="parent_id"'}
        )
        with (
            mute_logger("odoo.addons.base.models.ir_ui_view"),
            self.assertRaisesRegex(ValidationError, "needs the attribute depends_on"),
        ):
            self.env["ir.ui.view"].create({**view, "arch": arch % ""})

    def test_says_what_is_wrong(self):
        self.assertRefused("needs the attribute default_group_by", DATES)
        self.assertRefused(
            "needs the attribute date_stop",
            'date_start="lastcall" default_group_by="user_id"',
        )
        self.assertRefused(
            "Unknown attributes.*wrong", f'{DATES} default_group_by="user_id" wrong="1"'
        )
        self.assertRefused("nothing", f'{DATES} default_group_by="nothing"')
        self.assertRefused(
            "cannot be used here", f'{DATES} default_group_by="user_id" color="name"'
        )
        self.assertRefused(
            "day, week, month, quarter, year and period",
            f'{DATES} default_group_by="user_id" scales="day,decade"',
        )
        self.assertRefused(
            "opens with one of the first five",
            f'{DATES} default_group_by="user_id" default_scale="period"',
        )
        self.assertRefused(
            "from 1, Monday, to 7, Sunday",
            f'{DATES} default_group_by="user_id" week_start="8"',
        )
        self.assertRefused(
            "not valid Python", f'{DATES} default_group_by="user_id" dashed="a b"'
        )
        self.assertRefused(
            "does not lead to records of the same model",
            f'{DATES} default_group_by="user_id" depends_on="user_id"',
        )
        self.assertRefused(
            "edit_depends: the field user_id does not lead to records of the same",
            f'{DATES} default_group_by="user_id" edit_depends="user_id"',
        )
        self.assertRefused(
            "swap: the field user_id is not a many2many",
            f'{DATES} default_group_by="user_id" swap="user_id"',
        )
        self.assertRefused(
            "nothing",
            f'{DATES} default_group_by="user_id" swap="nothing"',
        )
        self.assertRefused(
            "plan is not a domain", f'{DATES} default_group_by="user_id" plan="[("'
        )
        self.assertRefused(
            "fields and a header", f'{DATES} default_group_by="user_id"', "<div/>"
        )
