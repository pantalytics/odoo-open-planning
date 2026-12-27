// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, expect, test } from "@odoo/hoot";
import { hover, queryAll } from "@odoo/hoot-dom";
import { animationFrame, mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { defineProjectModels, ProjectTask } from "@project/../tests/project_models";
import { fields, mountView, onRpc } from "@web/../tests/web_test_helpers";

defineProjectModels();

const domains = [];
const bar = (id) => `.o_pan_gantt_bar[data-id="${id}"]`;

beforeEach(() => {
    mockDate("2030-01-09 10:00:00");
    mockTimeZone(0);
    domains.length = 0;
    onRpc("has_access", () => true);
    onRpc("pan_gantt_load", ({ model, args }) => {
        domains.push(args[0]);
        const records =
            model === "project.project"
                ? [{ id: 1, display_name: "House", date_start: "2030-01-07", date: "2030-01-11", user_id: false }]
                : [1, 2].map((id) => ({
                      id,
                      display_name: `Task ${id}`,
                      project_id: [id, `Project ${id}`],
                      allow_task_dependencies: id === 1,
                      depend_on_ids: [],
                      pan_planned_start: `2030-01-0${id + 6} 08:00:00`,
                      date_deadline: `2030-01-0${id + 6} 16:00:00`,
                  }));
        return { records, count: records.length, rows: null, info: {}, marks: [], names: {} };
    });
});

const mountProjects = (context) =>
    mountView({
        type: "pan_gantt",
        resModel: "project.project",
        domain: [["is_template", "=", false]],
        arch: `<pan_gantt date_start="date_start" date_stop="date" default_group_by="user_id" default_scale="month" js_class="pan_project_project_gantt"><field name="user_id"/></pan_gantt>`,
        searchViewArch: `<search><filter string="Templates" name="templates" context="{'render_project_templates': True}" domain="[('is_template', '=', True)]"/></search>`,
        context,
    });

test("the filter Templates shows templates, as in the other views of projects", async () => {
    await mountProjects({ search_default_templates: 1 });
    const last = JSON.stringify(domains.at(-1));
    expect(last).toInclude(`["is_template","=",true]`);
    expect(last).not.toInclude(`["is_template","=",false]`);
    expect(bar(1)).toHaveCount(1);
});

test("without it there are no templates", async () => {
    await mountProjects({});
    expect(domains.at(-1)).toEqual([["is_template", "=", false]]);
});

test.tags("desktop");
test("a line can start only where the project works with dependencies", async () => {
    ProjectTask._fields.pan_planned_start = fields.Datetime();
    ProjectTask._fields.allow_task_dependencies = fields.Boolean();
    await mountView({
        type: "pan_gantt",
        resModel: "project.task",
        arch: `<pan_gantt date_start="pan_planned_start" date_stop="date_deadline" default_group_by="project_id" default_scale="week"
            depends_on="depend_on_ids" edit_depends="depend_on_ids" js_class="pan_project_task_gantt"><field name="depend_on_ids"/><field name="project_id"/><field name="allow_task_dependencies" invisible="1"/></pan_gantt>`,
        searchViewId: false,
    });
    expect(queryAll(".o_pan_gantt_bar")).toHaveLength(2);
    await hover(bar(2));
    await animationFrame();
    expect(".o_pan_gantt_dot").toHaveCount(0);
    await hover(bar(1));
    await animationFrame();
    expect(".o_pan_gantt_dot").toHaveCount(1);
});
