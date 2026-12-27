# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import ast

from lxml import etree

from odoo import fields, models
from odoo.tools.view_validation import get_expression_field_names

# Attributes of <pan_gantt> that name a field, and the types that field may have.
FIELD_ATTRIBUTES = {
    "date_start": ("datetime", "date"),
    "date_stop": ("datetime", "date"),
    "color": ("integer", "many2one"),
    "progress": ("float", "integer"),
    "capacity": ("float", "integer", "monetary"),
    "ask": ("selection",),
    "depends_on": ("many2many", "one2many", "many2one"),
    "edit_depends": ("many2many", "many2one"),
}
# Attributes that hold a Python expression over the fields of a record.
EXPRESSION_ATTRIBUTES = (
    "dashed",
    "warning",
    "danger",
    "readonly",
    "fixed_length",
    "ask_if",
)
# Attributes that hold names of fields.
# label is the same as label_fields, but Odoo has translators translate any attribute with that name.
NAMES_ATTRIBUTES = ("default_group_by", "label_fields", "label", "swap")
ATTRIBUTES = {
    *FIELD_ATTRIBUTES,
    *EXPRESSION_ATTRIBUTES,
    *NAMES_ATTRIBUTES,
    "__validate__",
    "capacity_split",
    "class",
    "create",
    "day_start",
    "day_stop",
    "default_scale",
    "delete",
    "edit",
    "fixed_rows",
    "form_view_id",
    "js_class",
    "limit",
    "multi_create_view",
    "plan",
    "scales",
    "show_time",
    "split",
    "string",
    "week_start",
}
SCALES = {"day", "week", "month", "quarter", "year"}


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    type = fields.Selection(selection_add=[("pan_gantt", "Gantt")])

    def _get_view_info(self):
        return {"pan_gantt": {"icon": "fa fa-tasks"}} | super()._get_view_info()

    def _is_qweb_based_view(self, view_type):
        return view_type == "pan_gantt" or super()._is_qweb_based_view(view_type)

    def _pan_gantt_must_have(self, node, name_manager, node_info):
        """The fields the root tag uses. What the view does not list itself is added to it, invisible."""
        for attribute in FIELD_ATTRIBUTES:
            if name := node.get(attribute):
                name_manager.must_have_fields(
                    node, {name}, node_info, (attribute, name)
                )
        for attribute in NAMES_ATTRIBUTES:
            value = node.get(attribute) or ""
            names = {name.strip() for name in value.split(",") if name.strip()}
            name_manager.must_have_fields(node, names, node_info, (attribute, value))
        for attribute in EXPRESSION_ATTRIBUTES:
            if expression := node.get(attribute):
                names = get_expression_field_names(expression)
                name_manager.must_have_fields(
                    node, names, node_info, (attribute, expression)
                )

    def _postprocess_tag_pan_gantt(self, node, name_manager, node_info):
        self._pan_gantt_must_have(node, name_manager, node_info)

    def _validate_tag_pan_gantt(self, node, name_manager, node_info):
        _ = self.env._
        try:
            self._pan_gantt_must_have(node, name_manager, node_info)
        except SyntaxError as error:
            self._raise_view_error(
                _("An expression of the Gantt view is not valid Python: %s", error),
                node,
            )
        if not node_info["validate"]:
            return
        if unknown := set(node.attrib) - ATTRIBUTES:
            self._raise_view_error(
                _("Unknown attributes of a Gantt view: %s", ", ".join(sorted(unknown))),
                node,
            )
        for required in ("date_start", "date_stop", "default_group_by"):
            if not node.get(required):
                self._raise_view_error(
                    _("A Gantt view needs the attribute %s", required), node
                )
        for attribute, types in FIELD_ATTRIBUTES.items():
            field = name_manager.model._fields.get(node.get(attribute) or "")
            if field and field.type not in types:
                self._raise_view_error(
                    _(
                        "%(attribute)s: the field %(field)s cannot be used here",
                        attribute=attribute,
                        field=field.name,
                    ),
                    node,
                )
        model = name_manager.model
        for attribute in ("depends_on", "edit_depends"):
            field = model._fields.get(node.get(attribute) or "")
            if field and field.comodel_name != model._name:
                self._raise_view_error(
                    _(
                        "%(attribute)s: the field %(field)s does not lead to records of the same model",
                        attribute=attribute,
                        field=field.name,
                    ),
                    node,
                )
        if node.get("edit_depends") and not node.get("depends_on"):
            self._raise_view_error(
                _("A Gantt view needs the attribute %s", "depends_on"), node
            )
        for name in (node.get("swap") or "").split(","):
            field = model._fields.get(name.strip())
            if field and field.type != "many2many":
                self._raise_view_error(
                    _("swap: the field %s is not a many2many", name.strip()), node
                )
        if plan := node.get("plan"):
            try:
                ast.parse(plan.strip(), mode="eval")
            except SyntaxError as error:
                self._raise_view_error(_("plan is not a domain: %s", error), node)
        for attribute in ("date_start", "date_stop"):
            field = name_manager.model._fields.get(node.get(attribute))
            if field and not field._description_sortable(self.env):
                self._raise_view_error(
                    _(
                        "%(attribute)s: the field %(field)s is not stored in the database, so there is no timeline of it",
                        attribute=attribute,
                        field=field.name,
                    ),
                    node,
                )
        if node.get("week_start", "1") not in "1234567":
            self._raise_view_error(
                _("week_start is a day from 1, Monday, to 7, Sunday"), node
            )
        # Period is from one day to another, as the user chooses: a view cannot open with it.
        scales = {scale.strip() for scale in (node.get("scales") or "week").split(",")}
        if (
            not scales <= SCALES | {"period"}
            or node.get("default_scale", "week") not in SCALES
        ):
            self._raise_view_error(
                _(
                    "The scales of a Gantt view are day, week, month, quarter, year and period; it opens with one of the first five"
                ),
                node,
            )
        for child in node.iterchildren(tag=etree.Element):
            if child.tag not in ("field", "header"):
                self._raise_view_error(
                    _("A Gantt view holds fields and a header, not %s", child.tag),
                    child,
                )
