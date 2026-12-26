// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, expect, test } from "@odoo/hoot";
import { hover, keyDown, keyUp, pointerDown, pointerUp, press, queryAllTexts, queryFirst, queryRect } from "@odoo/hoot-dom";
import { advanceTime, animationFrame, mockDate, mockTimeZone, mockTouch } from "@odoo/hoot-mock";
import {
    contains,
    defineModels,
    defineParams,
    fields,
    getMockEnv,
    models,
    mountView,
    mockService,
    onRpc,
    patchWithCleanup,
    toggleMenuItem,
    toggleSearchBarMenu,
} from "@web/../tests/web_test_helpers";

class Worker extends models.Model {
    _name = "worker";
    name = fields.Char();
    _records = [
        { id: 1, name: "Ann" },
        { id: 2, name: "Bob" },
        { id: 3, name: "Cas" },
    ];
}

class Shift extends models.Model {
    _name = "shift";
    name = fields.Char();
    worker_id = fields.Many2one({ relation: "worker" });
    team_ids = fields.Many2many({ relation: "worker" });
    before_ids = fields.Many2many({ relation: "shift" });
    start = fields.Datetime();
    stop = fields.Datetime();
    hours = fields.Float();
    color = fields.Integer();
    done = fields.Integer();
    is_locked = fields.Boolean();
    repeated = fields.Boolean();
    state = fields.Selection({ selection: [["draft", "Draft"], ["sent", "Sent"]] });
    scope = fields.Selection({ selection: [["this", "Only this"], ["later", "This and later"]] });
    _records = [
        { id: 1, name: "Bar", worker_id: 1, start: "2026-12-21 08:00:00", stop: "2026-12-21 16:00:00", hours: 8, state: "draft", done: 50, color: 3 },
        { id: 2, name: "Door", worker_id: 1, start: "2026-12-23 08:00:00", stop: "2026-12-23 16:00:00", hours: 8, state: "sent" },
        { id: 3, name: "Till", worker_id: 2, start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00", hours: 8, state: "sent", team_ids: [1, 2] },
        { id: 4, name: "Open", worker_id: false, start: "2026-12-24 08:00:00", stop: "2026-12-24 16:00:00", hours: 8, state: "draft" },
    ];
    _views = {
        form: `<form><field name="name"/><field name="worker_id"/><field name="start"/><field name="stop"/></form>`,
        search: `<search><filter name="by_state" string="By state" context="{'group_by': 'state'}"/><filter name="sent" string="Sent ones" domain="[['state', '=', 'sent']]"/></search>`,
    };

    pan_gantt_write(ids, vals) {
        return this.write(ids, vals);
    }

    pan_gantt_plan(ids, vals) {
        return this.write(ids, vals);
    }
}

defineModels([Worker, Shift]);
defineParams({ lang_parameters: { week_start: 1, time_format: "%H:%M:%S" } });

// The server's side: the records of the period, all workers as rows, and what is known about Ann.
let extra;
let loads;
beforeEach(() => {
    loads = [];
    extra = { info: { 1: { capacity: 12, unavailable: [["2026-12-25 00:00:00", "2026-12-27 00:00:00", "Holiday"]] } } };
    mockDate("2026-12-22 10:00:00");
    mockTimeZone(0);
    onRpc("pan_gantt_load", function ({ args, kwargs }) {
        const [domain, names, start, stop, groupBy, period] = args;
        loads.push([period.first_day, period.last_day, groupBy.join()].join(" "));
        const records = this.env.shift.search_read(
            [...domain, [start, "<", period.stop], [stop, ">", period.start]], names, 0, kwargs.limit || null
        );
        const rows = [{ id: false, name: "Open shifts" }, { id: 1, name: "Ann" }, { id: 2, name: "Bob" }, { id: 3, name: "Cas" }];
        return {
            records,
            count: extra.count || records.length,
            rows: groupBy.join() === "worker_id" ? rows : null,
            info: groupBy.at(-1) === "worker_id" ? extra.info : {},
            marks: extra.marks || [],
            names: { team_ids: { 1: "Ann", 2: "Bob", 3: "Cas" } },
        };
    });
});

// The server adds the fields that attributes use; the mock server does not.
const hidden = ["state", "color", "done", "repeated", "scope", "team_ids", "before_ids", "worker_id", "start", "stop"]
    .map((name) => `<field name="${name}" invisible="1"/>`)
    .join("");
const arch = (attributes = "", inside = `<field name="name"/><field name="hours"/>`) => `
    <pan_gantt date_start="start" date_stop="stop" default_group_by="worker_id" default_scale="week" label_fields="worker_id,name" show_time="1" ${attributes}>${inside}${hidden}</pan_gantt>`;
const mount = (attributes, inside, options = {}) =>
    mountView({ type: "pan_gantt", resModel: "shift", arch: arch(attributes, inside), searchViewId: false, ...options });

const labels = () => queryAllTexts(".o_pan_gantt_name");
const bar = (id) => `.o_pan_gantt_bar[data-id="${id}"]`;
const cells = (row) => `.o_pan_gantt_row:eq(${row}) .o_pan_gantt_cells`;
/** Where a column of a row is, for the pointer. */
const at = (row, column) => {
    const { width, height } = queryRect(cells(row));
    return { relative: true, position: { x: (width * column) / 7, y: height / 2 } };
};
const drop = (row, column) => pointerUp(cells(row), at(row, column));
async function dragTo(from, options, toRow, toColumn) {
    await pointerDown(from, options);
    await hover(cells(toRow), at(toRow, toColumn));
    await hover(cells(toRow), at(toRow, toColumn));
    await animationFrame();
}

test("a row for everybody, also who has nothing, and bars with the time", async () => {
    await mount();
    expect(loads).toEqual(["2026-12-21 2026-12-27 worker_id"]);
    expect(labels()).toEqual(["Open shifts", "Ann", "Bob", "Cas"]);
    expect(".o_pan_gantt_bar").toHaveCount(4);
    expect(bar(1)).toHaveText("8:00 - 16:00Bar");
    // On a phone there is no room for the number of the week.
    expect(".o_pan_gantt_title").toHaveText(getMockEnv().isSmall ? "Dec 2026" : /December 2026.*52/s);
    expect(".o_pan_gantt_column_today").toHaveCount(2);
});

test("capacity: hours of the row against what fits, over it is marked, and a total per day", async () => {
    await mount(`capacity="hours"`);
    expect(".o_pan_gantt_row:eq(1) .o_pan_gantt_amount").toHaveText("16 / 12");
    expect(".o_pan_gantt_row:eq(1) .o_pan_gantt_amount").toHaveClass("text-danger");
    expect(".o_pan_gantt_row:eq(2) .o_pan_gantt_amount").toHaveText("8");
    expect(queryAllTexts(".o_pan_gantt_foot .o_pan_gantt_column")).toEqual(["8", "8", "8", "8", "", "", ""]);
});

test("closed time is drawn with its reason", async () => {
    await mount();
    expect(".o_pan_gantt_closed_reason").toHaveCount(1);
    expect(".o_pan_gantt_closed").toHaveAttribute("title", "Holiday");
});

test("dashed, warning, color and progress come from the record", async () => {
    await mount(`dashed="state == 'draft'" warning="hours &gt; 7 and id == 2" color="color" progress="done"`);
    expect(bar(1)).toHaveClass(["o_pan_gantt_bar_dashed", "o_pan_gantt_color_3"]);
    expect(bar(2)).not.toHaveClass("o_pan_gantt_bar_dashed");
    expect(`${bar(2)} .o_pan_gantt_mark`).toHaveCount(1);
    expect(".o_pan_gantt_mark").toHaveCount(1);
    expect(`${bar(1)} .o_pan_gantt_progress`).toHaveAttribute("style", "width: 50%;");
});

test("previous, next, today and scale read only that period", async () => {
    await mount();
    await contains(".o_pan_gantt_next").click();
    await contains(".o_pan_gantt_previous").click();
    await contains(".o_pan_gantt_previous").click();
    await contains(".o_pan_gantt_today").click();
    await contains(".scale_button_selection").click();
    await contains(".o_scale_button_month").click();
    expect(loads).toEqual([
        "2026-12-21 2026-12-27 worker_id",
        "2026-12-28 2027-01-03 worker_id",
        "2026-12-21 2026-12-27 worker_id",
        "2026-12-14 2026-12-20 worker_id",
        "2026-12-21 2026-12-27 worker_id",
        "2026-12-01 2026-12-31 worker_id",
    ]);
});

test("filter and group from the search bar", async () => {
    await mount("", undefined, { searchViewId: undefined, searchViewArch: Shift._views.search });
    await toggleSearchBarMenu();
    await toggleMenuItem("Sent ones");
    expect(".o_pan_gantt_bar").toHaveCount(2);
    await toggleMenuItem("Sent ones");
    await toggleMenuItem("By state");
    expect(labels()).toEqual(["Draft", "Sent"]);
});

test("two groups: the outer one folds", async () => {
    await mount("", undefined, { groupBy: ["state", "worker_id"] });
    expect(labels()).toEqual(["Draft", "None", "Ann", "Sent", "Ann", "Bob"]);
    await contains(".o_pan_gantt_label_group:eq(0)").click();
    expect(labels()).toEqual(["Draft", "Sent", "Ann", "Bob"]);
});

test.tags("desktop");
test("a many2many group shows the record on every row, and dropping it on another does nothing", async () => {
    onRpc("shift", "pan_gantt_write", () => expect.step("write"));
    await mount("", undefined, { groupBy: ["team_ids"], domain: [["id", "=", 3]] });
    expect(labels()).toEqual(["Ann", "Bob"]);
    expect(bar(3)).toHaveCount(2);
    await dragTo(`${bar(3)}:eq(0)`, {}, 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect.verifySteps([]);
});

test.tags("desktop");
test("drag to another day and another row", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount();
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    expect(".o_pan_gantt_ghost").toHaveText("8:00 - 16:00");
    await drop(3, 2.5);
    await animationFrame();
    expect.verifySteps([
        [[1], { start: "2026-12-23 08:00:00", stop: "2026-12-23 16:00:00", worker_id: 3 }],
    ]);
    expect(`.o_pan_gantt_row:eq(3) ${bar(1)}`).toHaveCount(1);
    expect(".o_pan_gantt_ghost").toHaveCount(0);
    expect(".modal").toHaveCount(0);
});

test.tags("desktop");
test("escape gives up a drag", async () => {
    onRpc("shift", "pan_gantt_write", () => expect.step("write"));
    await mount();
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    await press("Escape");
    await drop(3, 2.5);
    await animationFrame();
    expect(".o_pan_gantt_ghost").toHaveCount(0);
    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);
    expect(loads).toHaveLength(1);
});

test.tags("desktop");
test("a drop outside the timeline does nothing", async () => {
    onRpc("shift", "pan_gantt_write", () => expect.step("write"));
    await mount(`capacity="hours"`);
    for (const outside of [".o_pan_gantt_label:eq(3)", ".o_pan_gantt_head", ".o_pan_gantt_foot", ".o_control_panel"]) {
        await dragTo(bar(1), at(1, 0.5), 3, 2.5);
        expect(".o_pan_gantt_ghost").not.toHaveClass("d-none");
        await hover(outside);
        await animationFrame();
        expect(".o_pan_gantt_ghost").toHaveClass("d-none");
        await pointerUp(outside);
        await animationFrame();
        expect(".o_pan_gantt_ghost").toHaveCount(0);
    }
    await dragTo(cells(3), at(3, 0.5), 3, 1.5);
    await pointerUp(".o_control_panel");
    await animationFrame();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);
    expect(loads).toHaveLength(1);
});

test.tags("desktop");
test("resize by hours", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount();
    const { width } = queryRect(cells(1));
    const handle = `${bar(1)} .o_pan_gantt_handle_stop`;
    const from = (queryRect(handle).x - queryRect(cells(1)).x + 2) / (width / 7);
    await pointerDown(handle, { relative: true, position: { x: 2, y: 5 } });
    await hover(cells(1), at(1, from - 2 / 24));
    await hover(cells(1), at(1, from - 2 / 24));
    await drop(1, from - 2 / 24);
    await animationFrame();
    expect.verifySteps([
        [[1], { stop: "2026-12-21 14:00:00" }],
    ]);
});

test.tags("desktop");
test("with ctrl a drag copies", async () => {
    onRpc("shift", "copy", ({ args }) => {
        expect.step(args);
        return [9];
    });
    await mount();
    await pointerDown(bar(1), at(1, 0.5));
    await keyDown("Control");
    await hover(cells(3), at(3, 0.5));
    await hover(cells(3), at(3, 0.6));
    await drop(3, 0.6);
    await keyUp("Control");
    await animationFrame();
    expect.verifySteps([
        [[1], { worker_id: 3, start: "2026-12-21 08:00:00", stop: "2026-12-21 16:00:00" }],
    ]);
});

test.tags("desktop");
test("drag over empty cells makes a record with the row and the days", async () => {
    await mount(`day_start="8" day_stop="16.5"`);
    await dragTo(cells(3), at(3, 0.5), 3, 1.5);
    await drop(3, 1.5);
    await animationFrame();
    expect(".modal .o_field_widget[name=worker_id] input").toHaveValue("Cas");
    expect(".modal .o_field_widget[name=start]").toHaveText(/21.*8:00|8:00/);
    await contains(".modal .o_field_widget[name=name] input").edit("New one");
    await contains(".modal .o_form_button_save").click();
    expect(".o_pan_gantt_row:eq(3) .o_pan_gantt_bar").toHaveCount(1);
});

test("the details say a day once", async () => {
    patchWithCleanup(Shift._records[1], { stop: "2026-12-24 16:00:00" });
    await mount();
    await contains(bar(3)).click();
    expect(".o_pan_gantt_popover .text-muted").toHaveText(/^Tuesday, December 22, 8:00 - 16:00$/);
    await contains(bar(2)).click();
    expect(".o_pan_gantt_popover .text-muted").toHaveText(/^Dec 23 8:00 - Dec 24 16:00$/);
});

test("a click on a bar shows its details, a click on an empty cell makes a record", async () => {
    await mount();
    await contains(bar(3)).click();
    expect(".o_pan_gantt_popover").toHaveText(/8:00 - 16:00/);
    expect(queryAllTexts(".o_pan_gantt_details dd")).toEqual(["Till", "08:00"]);
    await contains(".o_pan_gantt_open").click();
    expect(".modal .o_form_view").toHaveCount(1);
    await contains(".modal .o_form_button_cancel").click();
    await contains(cells(3)).click(at(3, 2.5));
    expect(".modal .o_field_widget[name=worker_id] input").toHaveValue("Cas");
});

test.tags("desktop");
test("what is readonly does not move, nor does anything without rights to write", async () => {
    onRpc("shift", "pan_gantt_write", () => expect.step("write"));
    await mount(`readonly="id == 1" create="0"`);
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    expect(".o_pan_gantt_ghost").toHaveCount(0);
    await drop(3, 2.5);
    expect(`${bar(1)} .o_pan_gantt_handle`).toHaveCount(0);
    expect(`${bar(2)} .o_pan_gantt_handle`).toHaveCount(2);
    expect(".o_pan_gantt_new").toHaveCount(0);
    await contains(cells(3)).click(at(3, 2.5));
    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);
    expect(loads).toHaveLength(1);
});

test.tags("desktop");
test("a finger that rests drags, a finger that moves scrolls", async () => {
    mockTouch(true);
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount();
    const fire = (target, type, { x, y }) =>
        target.dispatchEvent(
            new PointerEvent(type, { bubbles: true, cancelable: true, isPrimary: true, pointerId: 7, pointerType: "touch", button: type === "pointermove" ? -1 : 0, clientX: x, clientY: y })
        );
    const el = queryFirst(bar(1));
    const { x, y } = queryRect(bar(1));
    const day = queryRect(cells(1)).width / 7;
    fire(el, "pointerdown", { x: x + 10, y: y + 5 });
    fire(window, "pointermove", { x: x + 10, y: y + 40 });
    await advanceTime(500);
    expect(".o_pan_gantt_ghost").toHaveCount(0);
    fire(el, "pointerdown", { x: x + 10, y: y + 5 });
    await advanceTime(500);
    expect(".o_pan_gantt_ghost").toHaveCount(1);
    fire(window, "pointermove", { x: x + 10 + day, y: y + 5 });
    fire(window, "pointerup", { x: x + 10 + day, y: y + 5 });
    await animationFrame();
    expect.verifySteps([
        [[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" }],
    ]);
});

test("by keyboard: go around, move, resize; one write for several keys", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount();
    queryFirst(bar(1)).focus();
    await press("ArrowRight");
    await animationFrame();
    expect(bar(2)).toBeFocused();
    await press("ArrowDown");
    await animationFrame();
    expect(bar(3)).toBeFocused();
    await press(["Control", "ArrowRight"]);
    await animationFrame();
    await press(["Control", "ArrowRight"]);
    await animationFrame();
    await press(["Control", "ArrowDown"]);
    await animationFrame();
    await press(["Shift", "ArrowLeft"]);
    await animationFrame();
    expect(`.o_pan_gantt_row:eq(3) ${bar(3)}`).toHaveCount(1);
    expect(bar(3)).toBeFocused();
    await advanceTime(1000);
    await animationFrame();
    expect.verifySteps([
        [[3], { start: "2026-12-24 08:00:00", stop: "2026-12-24 15:00:00", worker_id: 3 }],
    ]);
    expect(bar(3)).toBeFocused();
    await press("Enter");
    await animationFrame();
    expect(".modal .o_form_view").toHaveCount(1);
});

test("delete by keyboard asks first", async () => {
    onRpc("shift", "unlink", ({ args }) => expect.step(args));
    await mount();
    queryFirst(bar(2)).focus();
    await press("Delete");
    await animationFrame();
    expect(".modal").toHaveCount(1);
    await contains(".modal .btn-primary, .modal .btn-danger").click();
    expect(bar(2)).toHaveCount(0);
    expect.verifySteps([[[2]]]);
});

test.tags("desktop");
test("asks what the change is for, and does nothing without an answer", async () => {
    Shift._records[0].repeated = true;
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount(`ask="scope" ask_if="repeated"`);
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect(queryAllTexts(".modal label")).toEqual(["Only this", "This and later"]);
    await contains(".modal .btn-secondary").click();
    expect.verifySteps([]);
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    await contains(".modal input[value=later]").click();
    await contains(".modal .o_pan_gantt_choose").click();
    expect.verifySteps([
        [[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00", scope: "later" }],
    ]);
});

test.tags("desktop");
test("a header button gets the period and the domain", async () => {
    mockService("action", {
        doActionButton(params) {
            const { pan_gantt_first_day, pan_gantt_last_day, pan_gantt_scale, pan_gantt_domain } = params.context;
            expect.step([params.name, params.type, pan_gantt_scale, pan_gantt_first_day, pan_gantt_last_day, pan_gantt_domain]);
        },
    });
    await mount("", `<header><button name="publish" type="object" string="Publish"/></header>`, { domain: [["id", ">", 0]] });
    await contains("button[name=publish]").click();
    expect.verifySteps([
        ["publish", "object", "week", "2026-12-21", "2026-12-27", [["id", ">", 0]]],
    ]);
});

test.tags("desktop");
test("a header button that opens nothing shows what it changed", async () => {
    mockService("action", {
        doActionButton() {
            expect.step("clear");
        },
    });
    await mount("", `<header><button name="clear" type="object" string="Clear"/></header>`);
    const before = loads.length;
    await contains("button[name=clear]").click();
    await animationFrame();
    expect.verifySteps(["clear"]);
    expect(loads.length).toBe(before + 1);
});

test.tags("desktop");
test("a server that refuses puts the bar back", async () => {
    expect.errors(1);
    onRpc("shift", "pan_gantt_write", () => {
        throw new Error("no");
    });
    await mount();
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    await drop(3, 2.5);
    await animationFrame();
    await animationFrame();
    expect(`.o_pan_gantt_row:eq(1) ${bar(1)}`).toHaveCount(1);
    expect.verifyErrors([/no/]);
});

test.tags("desktop");
test("a drag sends what the screen showed", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args[2]));
    await mount("", undefined, { groupBy: ["state"] });
    await dragTo(bar(1), at(0, 0.5), 0, 1.5);
    await drop(0, 1.5);
    await animationFrame();
    expect.verifySteps([
        { start: "2026-12-21 08:00:00", stop: "2026-12-21 16:00:00", state: "draft", worker_id: 1 },
    ]);
});

test.tags("desktop");
test("with fixed rows a bar only moves in time", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount(`fixed_rows="1"`);
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    await drop(3, 2.5);
    await animationFrame();
    expect.verifySteps([[[1], { start: "2026-12-23 08:00:00", stop: "2026-12-23 16:00:00" }]]);
    expect(`.o_pan_gantt_row:eq(1) ${bar(1)}`).toHaveCount(1);
});

test("over the end of a year the title has both years", async () => {
    mockDate("2026-12-30 10:00:00");
    await mount();
    expect(".o_pan_gantt_title").toHaveText(/Dec(ember)? 2026 - Jan(uary)? 2027/);
});

test("the attribute label still names the fields on a bar", async () => {
    await mountView({ type: "pan_gantt", resModel: "shift", searchViewId: false, arch: arch().replace("label_fields", "label") });
    expect(bar(1)).toHaveText("8:00 - 16:00Bar");
});

test.tags("mobile");
test("another week opens at its first day", async () => {
    mockDate("2026-12-26 10:00:00");
    await mount();
    expect(queryFirst(".o_pan_gantt_scroller").scrollLeft).toBeGreaterThan(0);
    await contains(".o_pan_gantt_next").click();
    expect(queryFirst(".o_pan_gantt_scroller").scrollLeft).toBe(0);
});

test.tags("desktop");
test("without a connection the bar goes back", async () => {
    expect.errors(1);
    await mount();
    const offline = () => {
        throw new Error("offline");
    };
    onRpc("shift", "pan_gantt_write", offline);
    onRpc("pan_gantt_load", offline);
    await dragTo(bar(1), at(1, 0.5), 3, 2.5);
    await drop(3, 2.5);
    await animationFrame();
    await animationFrame();
    expect(`.o_pan_gantt_row:eq(1) ${bar(1)}`).toHaveCount(1);
    expect(".o_pan_gantt_bar").toHaveCount(4);
    expect.verifyErrors([/offline/]);
});

test("a week starts on the day the view says, whatever the language", async () => {
    defineParams({ lang_parameters: { week_start: 7 } });
    await mount(`week_start="1"`);
    expect(loads).toEqual(["2026-12-21 2026-12-27 worker_id"]);
    expect(".o_pan_gantt_title").toHaveText(getMockEnv().isSmall ? "Dec 2026" : /December 2026.*52/s);
});

test("without that the week is the one of the language", async () => {
    defineParams({ lang_parameters: { week_start: 7 } });
    await mount();
    expect(loads).toEqual(["2026-12-20 2026-12-26 worker_id"]);
});

test("time that is closed perhaps is drawn lighter", async () => {
    extra.info[1].unavailable = [["2026-12-25 00:00:00", "2026-12-26 00:00:00", "Asked", true]];
    await mount();
    expect(".o_pan_gantt_closed_light").toHaveAttribute("title", "Asked");
});

test("says when there are more records than it shows", async () => {
    extra.count = 12000;
    await mount();
    expect("[role=status]").toHaveText(/4 of 12000 shown/);
});

test.tags("mobile");
test("on a phone the header buttons are in a menu", async () => {
    mockService("action", { doActionButton: (params) => expect.step(params.name) });
    await mount("", `<header><button name="publish" type="object" string="Publish"/></header>`);
    expect(".o_pan_gantt_bar").toHaveCount(4);
    await contains(".o_pan_gantt_more").click();
    await contains(".o-dropdown-item:contains(Publish)").click();
    expect.verifySteps(["publish"]);
});

test("danger draws a bar red and tells who cannot see that", async () => {
    await mount(`danger="state == 'sent'"`);
    expect(bar(2)).toHaveClass("o_pan_gantt_bar_danger");
    expect(bar(1)).not.toHaveClass("o_pan_gantt_bar_danger");
    expect(bar(2)).toHaveAttribute("aria-label", /Warning$/);
});

test.tags("desktop");
test("fixed_length: a bar moves, but has no ends to drag", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    await mount(`fixed_length="id == 1"`);
    expect(`${bar(1)} .o_pan_gantt_handle`).toHaveCount(0);
    expect(`${bar(2)} .o_pan_gantt_handle`).toHaveCount(2);
    await contains(bar(1)).focus();
    await press(["shift", "ArrowRight"]);
    await advanceTime(1000);
    expect.verifySteps([]);
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect.verifySteps([[[1], { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00" }]]);
});

test.tags("desktop");
test("an end the server works out: a bar moves by its start alone, when the view says so", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args.slice(0, 2)));
    patchWithCleanup(Shift._fields.stop, { readonly: true });
    await mount(`fixed_length="1"`);
    expect(".o_pan_gantt_handle").toHaveCount(0);
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect.verifySteps([[[1], { start: "2026-12-22 08:00:00" }]]);
});

test.tags("desktop");
test("an end the server works out, and a view that does not know: nothing moves", async () => {
    onRpc("shift", "pan_gantt_write", () => expect.step("write"));
    patchWithCleanup(Shift._fields.stop, { readonly: true });
    await mount();
    await dragTo(bar(1), at(1, 0.5), 1, 1.5);
    await drop(1, 1.5);
    await animationFrame();
    expect.verifySteps([]);
});

test("a line from what comes first, red when the other starts too early", async () => {
    Shift._records[1].before_ids = [1];
    Shift._records[2].before_ids = [2];
    await mount(`depends_on="before_ids"`);
    expect(".o_pan_gantt_link").toHaveCount(2);
    expect(".o_pan_gantt_link_on").toHaveCount(1);
    expect(".o_pan_gantt_link_on").not.toHaveClass("o_pan_gantt_link_late");
    expect(".o_pan_gantt_link_back").toHaveClass(["o_pan_gantt_link_late", "o_pan_gantt_link_down"]);
    // From the end of the first, Monday evening, to the start of the second, Wednesday morning.
    const [line, first, second] = [".o_pan_gantt_link_on", bar(1), bar(2)].map((one) => queryRect(one));
    expect(Math.abs(line.left - first.right)).toBeLessThan(12);
    expect(Math.abs(line.right - second.left)).toBeLessThan(4);
});

test("no line to what is not on the screen", async () => {
    Shift._records[1].before_ids = [1];
    await mount(`depends_on="before_ids"`, undefined, { domain: [["id", "!=", 1]] });
    expect(".o_pan_gantt_bar").toHaveCount(3);
    expect(".o_pan_gantt_link").toHaveCount(0);
});

test.tags("desktop");
test("swap: a drag to another row of a many2many swaps that one value", async () => {
    onRpc("shift", "pan_gantt_write", ({ args }) => expect.step(args));
    Shift._records[0].team_ids = [3];
    await mount(`swap="team_ids"`, undefined, { groupBy: ["team_ids"], domain: [["id", "in", [1, 3]]] });
    expect(labels()).toEqual(["Ann", "Bob", "Cas"]);
    await dragTo(`.o_pan_gantt_row:eq(0) ${bar(3)}`, {}, 2, 1.5);
    await drop(2, 1.5);
    await animationFrame();
    const seen = { start: "2026-12-22 08:00:00", stop: "2026-12-22 16:00:00", team_ids: [1, 2], worker_id: 2 };
    expect.verifySteps([[[3], { team_ids: [[3, 1], [4, 3]] }, seen]]);
    expect(`.o_pan_gantt_row ${bar(3)}`).toHaveCount(2);
});

test("capacity_split: hours are divided over the rows a record is on", async () => {
    await mount(`capacity="hours" capacity_split="1"`, undefined, { groupBy: ["team_ids"], domain: [["id", "=", 3]] });
    expect(queryAllTexts(".o_pan_gantt_amount")).toEqual(["4", "4"]);
    expect(queryAllTexts(".o_pan_gantt_foot .o_pan_gantt_column")[1]).toBe("8");
});

test.tags("desktop");
test("plan: an empty spot is filled with a record that has no time yet", async () => {
    Shift._records.push(
        { id: 5, name: "No time", worker_id: 3, state: "draft" },
        { id: 6, name: "Of Bob", worker_id: 2, state: "draft" },
        { id: 7, name: "Sent already", worker_id: 3, state: "sent" }
    );
    Shift._views.list = `<list><field name="name"/></list>`;
    onRpc("has_group", () => true);
    onRpc("shift", "pan_gantt_plan", ({ args, kwargs }) => expect.step([...args, kwargs.context.pan_gantt_scale]));
    await mount(`plan="[('state', '=', 'draft')]" day_start="8" day_stop="16"`);
    await contains(cells(3)).click(at(3, 2.5));
    expect(".modal .modal-title").toHaveText("Plan");
    expect(queryAllTexts(".modal .o_data_row")).toEqual(["No time"]);
    await contains(".modal .o_data_cell").click();
    await animationFrame();
    expect.verifySteps([[[5], { start: "2026-12-23 08:00:00", stop: "2026-12-23 16:00:00" }, "start", "stop", "week"]]);
    expect(`.o_pan_gantt_row:eq(3) ${bar(5)}`).toHaveCount(1);
    // Something new is one more click.
    await contains(cells(3)).click(at(3, 4.5));
    await contains(".modal .o_create_button").click();
    expect(".modal .o_field_widget[name=worker_id] input").toHaveValue("Cas");
});

test("plan needs the right to write, not the one to create", async () => {
    await mount(`plan="[]" edit="0" create="0"`);
    await contains(cells(3)).click(at(3, 2.5));
    expect(".modal").toHaveCount(0);
});

test("marks: over all rows, or on the row they belong to", async () => {
    extra.marks = [
        { at: "2026-12-23", name: "Delivery" },
        { at: "2026-12-23", name: "Invoice", danger: true },
        { at: "2026-12-27", name: "Last day" },
        { at: "2026-12-28", name: "Next week" },
        { at: "2026-12-24", name: "Of Ann", row: 1, done: true },
    ];
    await mount();
    expect(queryAllTexts(".o_pan_gantt_marks .o_pan_gantt_flag")).toEqual(["Delivery, Invoice", "Last day"]);
    expect(".o_pan_gantt_marks .o_pan_gantt_flag:eq(0)").toHaveClass("o_pan_gantt_flag_danger");
    expect(".o_pan_gantt_mark_line").toHaveCount(2);
    expect(queryAllTexts(".o_pan_gantt_row .o_pan_gantt_flag")).toEqual(["Of Ann"]);
    expect(".o_pan_gantt_row:eq(1) .o_pan_gantt_flag").toHaveClass("o_pan_gantt_flag_done");
    // At the end of its day.
    const { right } = queryRect(".o_pan_gantt_head .o_pan_gantt_column:eq(2)");
    expect(Math.abs(queryRect(".o_pan_gantt_marks .o_pan_gantt_flag:eq(0)").right - right)).toBeLessThan(2);
});
