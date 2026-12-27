# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Every module goes on its own from a database with data in it, and comes back.

For tools/ci_test.sh, on the standard input of ``odoo shell`` on a database that may be thrown away. MODULES are the
modules of this repository, by space. Fails when Odoo cannot take one away, leaves something of it behind, loses a
record of Odoo or has an action that does not open after it.
"""

import os
from datetime import timedelta

from odoo import api, fields

OURS = os.environ["MODULES"].split()


def fresh():
    """An environment on the registry as it is after a module went or came."""
    return api.Environment(env.cr, api.SUPERUSER_ID, {})  # noqa: F821


def modules(e, names):
    return e["ir.module.module"].search([("name", "in", names)], order="name")


def installed(e):
    return set(
        modules(e, OURS).filtered(lambda m: m.state == "installed").mapped("name")
    )


def make_data(e):
    """Records of Odoo with our fields filled in, and records of our own. Gives the ones of Odoo."""
    start = fields.Datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
    stop = start + timedelta(hours=8)
    kept = []
    if "project.task" in e:
        project = e["project.project"].create({"name": "Uninstall"})
        values = {"name": "Task", "project_id": project.id, "date_deadline": stop}
        if "pan_planned_start" in e["project.task"]._fields:
            values["pan_planned_start"] = start
        kept.append(e["project.task"].create(values))
    if "mrp.production" in e:
        center = e["mrp.workcenter"].create({"name": "Uninstall"})
        product = e["product.product"].create(
            {"name": "Uninstall", "is_storable": True}
        )
        step = {"name": "Cut", "workcenter_id": center.id, "time_cycle_manual": 60}
        bom = e["mrp.bom"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "operation_ids": [(0, 0, step)],
            }
        )
        order = e["mrp.production"].create(
            {"product_id": product.id, "bom_id": bom.id, "date_start": start}
        )
        order.action_confirm()
        order.button_plan()
        kept += [order, order.workorder_ids]
    if "hr.employee" in e:
        employee = e["hr.employee"].create({"name": "Uninstall"})
        kept.append(employee)
        if "pan.planning.shift" in e:
            shift = {
                "resource_id": employee.resource_id.id,
                "start": start,
                "stop": stop,
            }
            e["pan.planning.shift"].create(shift)
        if "hr.attendance" in e:
            attendance = {
                "employee_id": employee.id,
                "check_in": start,
                "check_out": stop,
            }
            kept.append(e["hr.attendance"].create(attendance))
    if "maintenance.request" in e:
        request = {"name": "Uninstall", "schedule_date": start}
        kept.append(e["maintenance.request"].create(request))
    if "event.track" in e:
        event = e["event.event"].create(
            {"name": "Uninstall", "date_begin": start, "date_end": stop}
        )
        track = {"name": "Uninstall", "event_id": event.id, "date": start}
        kept += [event, e["event.track"].create(track)]
    return [(record._name, record.ids) for record in kept]


def made_by(e, names):
    """The columns and tables of modules, and the gantt views."""
    data = e["ir.model.data"].search([("module", "in", names)])
    ids = {
        model: data.filtered(lambda d, m=model: d.model == m).mapped("res_id")
        for model in set(data.mapped("model"))
    }
    # A field of Odoo that a module of ours changes is Odoo's too.
    others = e["ir.model.data"].search(
        [("module", "not in", names), ("model", "in", ["ir.model.fields", "ir.model"])]
    )
    known = {(d.model, d.res_id) for d in others}
    found = e["ir.model.fields"].browse(
        [
            i
            for i in ids.get("ir.model.fields", [])
            if ("ir.model.fields", i) not in known
        ]
    )
    columns = {
        (e[f.model]._table, f.name)
        for f in found
        if f.store and f.model in e and not e[f.model]._abstract
    }
    models = e["ir.model"].browse(
        [i for i in ids.get("ir.model", []) if ("ir.model", i) not in known]
    )
    tables = {
        e[m.model]._table for m in models if m.model in e and not e[m.model]._abstract
    }
    return columns, tables


def check(e, gone, columns, tables, kept, when):
    problems = []
    e.cr.execute(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
    )
    there = set(e.cr.fetchall())
    problems += [f"column {t}.{c} is still there" for t, c in sorted(columns & there)]
    problems += [
        f"table {t} is still there" for t in sorted(tables & {t for t, __ in there})
    ]
    if left := e["ir.model.data"].search_count([("module", "in", list(gone))]):
        problems.append(f"{left} records of {', '.join(sorted(gone))} are still there")
    for name, ids in kept:
        if name in e and len(e[name].browse(ids).exists()) != len(ids):
            problems.append(f"a record of {name} is gone")
    for action in e["ir.actions.act_window"].search([]):
        if action.res_model not in e:
            problems.append(f"{action.name} opens {action.res_model}, which is gone")
            continue
        for view_id, view_type in action.views:
            try:
                e[action.res_model].get_view(view_id or None, view_type)
            except Exception as error:  # noqa: BLE001
                problems.append(f"{action.name}, {view_type}: {error}")
    if problems:
        raise SystemExit(f"FAILED {when}:\n" + "\n".join(problems))


kept = make_data(env)  # noqa: F821
env.cr.commit()  # noqa: F821
everything = installed(fresh())
for name in sorted(everything):
    now = fresh()
    going = modules(now, [name])
    names = {name, *(going.downstream_dependencies().mapped("name"))} & everything
    columns, tables = made_by(now, list(names))
    going.button_immediate_uninstall()
    now = fresh()
    gone = everything - installed(now)
    if gone != names:
        raise SystemExit(
            f"FAILED: {name} takes {sorted(gone)} along, not {sorted(names)}"
        )
    check(now, gone, columns, tables, kept, f"without {name}")
    modules(now, list(gone)).button_immediate_install()
    now = fresh()
    if installed(now) != everything:
        raise SystemExit(
            f"FAILED: {sorted(everything - installed(now))} did not come back"
        )
    check(now, set(), set(), set(), kept, f"with {name} again")
    print(f"uninstall: {name} went ({len(gone)}) and came back", flush=True)
print(f"uninstall: {len(everything)} modules checked", flush=True)
