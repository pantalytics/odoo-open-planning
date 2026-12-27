// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { parseExpr } from "@web/core/py_js/py";
import { exprToBoolean } from "@web/core/utils/strings";
import { visitXML } from "@web/core/utils/xml";
import { processButton } from "@web/views/utils";
import { SCALES } from "./pan_gantt_scales";

const list = (value) =>
    (value || "")
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean);

export class PanGanttArchParser {
    parse(arch, relatedModels, resModel) {
        const { fields } = relatedModels[resModel];
        const attr = (name) => arch.getAttribute(name);
        // A field the user has no rights to is not in the description, whatever the attribute says.
        const field = (name) => (attr(name) in fields ? attr(name) : null);
        const expression = (name) => (attr(name) ? parseExpr(attr(name)) : null);
        const fieldNames = new Set(["display_name"]);
        const popoverFields = [];
        const buttons = [];
        visitXML(arch, (node) => {
            if (node.tagName === "field" && node.getAttribute("name") in fields) {
                const name = node.getAttribute("name");
                fieldNames.add(name);
                if (!exprToBoolean(node.getAttribute("invisible"))) {
                    popoverFields.push({ name, string: node.getAttribute("string") || fields[name].string });
                }
            } else if (node.tagName === "button") {
                // Shown with the bars that are selected, and called on those.
                const ofSelection = node.getAttribute("display") === "selection";
                const button = processButton(node);
                const isPrimary = /\b(btn-primary|oe_highlight)\b/.test(button.className);
                buttons.push({ id: buttons.length, ...button, ofSelection, isPrimary });
            }
        });
        let scales = list(attr("scales")).filter((scale) => scale in SCALES);
        scales = scales.length ? scales : Object.keys(SCALES);
        // A period of one's own has no days yet: it is chosen, not opened with.
        const first = scales.find((name) => name !== "period") || "week";
        const scale = scales.includes(attr("default_scale")) ? attr("default_scale") : first;
        // An end that the server works out from the start: a bar can move, when the view says its length is fixed.
        const isStopReadonly = fields[attr("date_stop")].readonly;
        const readonlyDates = fields[attr("date_start")].readonly || (isStopReadonly && !attr("fixed_length"));
        return {
            dateStart: attr("date_start"),
            dateStop: attr("date_stop"),
            defaultGroupBy: list(attr("default_group_by")),
            color: field("color"),
            progress: field("progress"),
            capacity: field("capacity"),
            capacitySplit: exprToBoolean(attr("capacity_split")),
            ask: field("ask"),
            askIf: expression("ask_if"),
            dashed: expression("dashed"),
            warning: expression("warning"),
            danger: expression("danger"),
            fixedLength: expression("fixed_length"),
            dependsOn: field("depends_on"),
            split: exprToBoolean(attr("split")),
            editDepends: field("edit_depends"),
            swap: list(attr("swap")).filter((name) => name in fields),
            plan: attr("plan"),
            readonly: expression("readonly"),
            label: list(attr("label_fields") || attr("label")).filter((name) => name in fields),
            fixedRows: exprToBoolean(attr("fixed_rows")),
            showTime: exprToBoolean(attr("show_time")),
            dayStart: parseFloat(attr("day_start") || "9"),
            dayStop: parseFloat(attr("day_stop") || "17"),
            formViewId: parseInt(attr("form_view_id"), 10) || false,
            limit: parseInt(attr("limit"), 10) || undefined,
            weekStart: parseInt(attr("week_start"), 10) || undefined,
            multiCreateView: attr("multi_create_view"),
            canCreate: exprToBoolean(attr("create"), true),
            canDelete: exprToBoolean(attr("delete"), true),
            canEdit: exprToBoolean(attr("edit"), true) && !readonlyDates,
            fieldNames: [...fieldNames],
            popoverFields,
            buttons,
            scales,
            scale,
        };
    }
}
