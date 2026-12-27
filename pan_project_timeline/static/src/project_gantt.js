// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { ProjectModelMixin } from "@project/views/project_model_mixin";
import { panGanttView } from "@pan_web_gantt/pan_gantt_view";
import { registry } from "@web/core/registry";

/** Odoo's filter Templates replaces the domain of the action, which leaves them out, in every view of projects. */
class ProjectGanttModel extends ProjectModelMixin(panGanttView.Model) {
    load(params = {}) {
        if (params.domain) {
            params = { ...params, domain: this._processSearchDomain(params.domain) };
        }
        return super.load(params);
    }
}

/** Tasks wait for each other only in projects that work with Task Dependencies. */
class ProjectTaskGanttModel extends panGanttView.Model {
    canLink(first, second) {
        return second.raw.allow_task_dependencies && super.canLink(first, second);
    }
}

class ProjectTaskGanttRenderer extends panGanttView.Renderer {
    getDot(bar) {
        return bar.record.raw.allow_task_dependencies ? super.getDot(bar) : null;
    }
}

const views = registry.category("views");
views.add("pan_project_project_gantt", { ...panGanttView, Model: ProjectGanttModel });
views.add("pan_project_task_gantt", { ...panGanttView, Model: ProjectTaskGanttModel, Renderer: ProjectTaskGanttRenderer });
