// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { registry } from "@web/core/registry";
import { PanGanttArchParser } from "./pan_gantt_arch_parser";
import { PanGanttController } from "./pan_gantt_controller";
import { PanGanttModel } from "./pan_gantt_model";
import { PanGanttRenderer } from "./pan_gantt_renderer";

export const panGanttView = {
    type: "pan_gantt",
    ArchParser: PanGanttArchParser,
    Controller: PanGanttController,
    Model: PanGanttModel,
    Renderer: PanGanttRenderer,
    searchMenuTypes: ["filter", "groupBy", "favorite"],

    props(genericProps, view) {
        const { arch, relatedModels, resModel } = genericProps;
        return {
            ...genericProps,
            archInfo: new view.ArchParser().parse(arch, relatedModels, resModel),
            Model: view.Model,
            Renderer: view.Renderer,
        };
    },
};

registry.category("views").add("pan_gantt", panGanttView);
