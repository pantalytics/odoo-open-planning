// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { Component, onWillStart, onWillUnmount, onWillUpdateProps, reactive, status, useRef, useState } from "@odoo/owl";
import { ConfirmationDialog, deleteConfirmationMessage } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { DateTimePickerPopover } from "@web/core/datetime/datetime_picker_popover";
import { Dialog } from "@web/core/dialog/dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { evaluateExpr } from "@web/core/py_js/py";
import { useBus, useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { QUARTERS } from "@web/search/utils/dates";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { ViewScaleSelector } from "@web/views/view_components/view_scale_selector";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { recall, useMemory } from "./pan_gantt_memory";
import { PanGanttSelection } from "./pan_gantt_selection";
import { countDays, weekNumber } from "./pan_gantt_scales";

const { DateTime } = luxon;

const OFFER_DELAY = 15000; // milliseconds a question stays: longer than something to read only
const SCALE_LABELS = {
    day: _t("Day"),
    week: _t("Week"),
    month: _t("Month"),
    quarter: _t("Quarter"),
    year: _t("Year"),
    period: _t("Custom Range"),
};

/** Puts the options of a selection field to the user, such as: only this one, or the later ones too. */
export class PanGanttAskDialog extends Component {
    static template = "pan_web_gantt.AskDialog";
    static components = { Dialog };
    static props = { close: Function, title: String, options: Array, onChoose: Function };

    setup() {
        this.state = useState({ value: this.props.options[0][0] });
    }

    choose() {
        this.props.onChoose(this.state.value);
        this.props.close();
    }
}

/** From which day to which: the scale period. */
export class PanGanttRangeDialog extends Component {
    static template = "pan_web_gantt.RangeDialog";
    static components = { DateTimeInput, Dialog };
    static props = { close: Function, range: Array, onChoose: Function };

    setup() {
        const [from, to] = this.props.range;
        this.state = useState({ from, to });
    }

    /** Two years at most: more columns than that nobody reads. */
    get last() {
        return this.state.from ? this.state.from.plus({ years: 2 }) : undefined;
    }

    get isValid() {
        const { from, to } = this.state;
        return Boolean(from && to && from <= to && to <= this.last);
    }

    /** Why these days are not a period, once both are there. */
    get problem() {
        const { from, to } = this.state;
        if (!from || !to || this.isValid) {
            return "";
        }
        return to < from ? _t("The last day is before the first.") : _t("Two years at most.");
    }

    choose() {
        this.props.onChoose([this.state.from, this.state.to]);
        this.props.close();
    }
}

/** Where to cut a record in two, for who has no mouse. */
export class PanGanttSplitDialog extends Component {
    static template = "pan_web_gantt.SplitDialog";
    static components = { DateTimeInput, Dialog };
    static props = {
        close: Function,
        type: { validate: (type) => ["date", "datetime"].includes(type) },
        at: Object,
        canCut: Function,
        onSplit: Function,
    };

    setup() {
        this.state = useState({ at: this.props.at });
    }

    get canCut() {
        return Boolean(this.state.at) && this.props.canCut(this.state.at);
    }

    split() {
        // A click straight from the input comes before the button is grey.
        if (!this.canCut) {
            return;
        }
        this.props.onSplit(this.state.at);
        this.props.close();
    }
}

export class PanGanttController extends Component {
    static template = "pan_web_gantt.Controller";
    static components = { CogMenu, Dropdown, DropdownItem, Layout, PanGanttSelection, SearchBar, ViewScaleSelector };
    static props = {
        ...standardViewProps,
        archInfo: Object,
        Model: Function,
        Renderer: Function,
        buttonTemplate: { type: String, optional: true },
    };

    setup() {
        this.action = useService("action");
        this.notification = useService("notification");
        this.ui = useService("ui");
        this.addDialog = useOwnedDialogs();
        const formView = (this.env.config.views || []).find((view) => view[1] === "form");
        this.formViewId = this.props.archInfo.formViewId || (formView && formView[0]) || false;
        const { Model, archInfo, resModel, fields } = this.props;
        const state = this.props.state || recall(this.props);
        // As useModel does: a view on top of this one names what its model needs.
        const services = Object.fromEntries(["orm", ...Model.services].map((name) => [name, useService(name)]));
        this.model = new Model(this.env, { ...archInfo, resModel, fields, state }, services);
        const search = ({ domain, context, groupBy }) => ({ domain, context, groupBy });
        onWillStart(async () => {
            await this.model.load(search(this.props));
            this.model.whenReady.resolve();
        });
        // Not useModel: it lets the screen wait for the read, and what is shown meanwhile would not be drawn.
        onWillUpdateProps((nextProps) => {
            this.model.load(search(nextProps));
        });
        useBus(this.model.bus, "update", () => this.render(true));
        const { dateStart, dateStop, multiCreateView } = this.props.archInfo;
        this.selection = reactive({
            visible: false,
            nbSelected: 0,
            multiCreateView: multiCreateView || "",
            showMultiCreateTimeRange: [dateStart, dateStop].every((name) => this.props.fields[name].type === "datetime"),
            resModel: this.props.resModel,
            context: this.props.context,
            onAdd: (values) => this.model.createSelected(values),
            onDelete: () => this.removeSelected(),
            onCancel: () => this.model.select(),
        });
        useBus(this.model.bus, "select", () => this.onSelect());
        useSetupAction({ rootRef: useRef("root"), getLocalState: () => this.model.exportedState });
        useMemory(() => this.model.exportedState, resModel);
        this.searchBarToggler = useSearchBarToggler();
        this.titleRef = useRef("title");
        this.picker = usePopover(DateTimePickerPopover, { position: "bottom-start" });
        onWillUnmount(() => this.closeOffer?.());
        useHotkey("alt+shift+arrowleft", () => this.move(-1), { allowRepeat: true });
        useHotkey("alt+shift+arrowright", () => this.move(1), { allowRepeat: true });
    }

    get rendererProps() {
        return {
            model: this.model,
            onOpen: this.open.bind(this),
            onCreate: this.fill.bind(this),
            onChange: this.change.bind(this),
            onCopy: this.copy.bind(this),
            onDelete: this.remove.bind(this),
            onDeleteSelected: this.removeSelected.bind(this),
            onSplit: this.split.bind(this),
            onLink: (first, second) => this.link(first, second, true),
            onUnlink: (first, second) => this.link(first, second, false),
        };
    }

    // ---------------------------------------------------------------------------------------------- period

    get scales() {
        const labels = this.ui.isSmall ? { ...SCALE_LABELS, period: _t("Custom") } : SCALE_LABELS;
        return Object.fromEntries(this.model.meta.scales.map((scale) => [scale, { description: labels[scale] }]));
    }

    get title() {
        const { period, scale } = this.model;
        const { start } = period;
        const last = period.stop.minus({ days: 1 });
        if (scale === "day") {
            const long = { weekday: "long", day: "numeric", month: "long", year: "numeric" };
            return start.toLocaleString(this.ui.isSmall ? { weekday: "short", day: "numeric", month: "short" } : long);
        }
        if (scale === "year") {
            return start.toFormat("y");
        }
        if (scale === "quarter") {
            // The weeks on the screen start and end outside it.
            const { quarter, year } = this.model.date;
            return `${QUARTERS[quarter].description} ${year}`;
        }
        if (scale === "period") {
            if (this.ui.isSmall) {
                return [start, last].map((date) => date.toLocaleString({ day: "numeric", month: "numeric" })).join(" - ");
            }
            const day = { day: "numeric", month: "short" };
            const end = last.toLocaleString({ ...day, year: "numeric" });
            if (start.hasSame(last, "day")) {
                return end;
            }
            return `${start.toLocaleString(start.year === last.year ? day : { ...day, year: "numeric" })} - ${end}`;
        }
        const month = this.ui.isSmall ? "LLL" : "LLLL";
        if (start.hasSame(last, "month")) {
            return start.toFormat(`${month} y`);
        }
        const from = start.toFormat(start.year === last.year ? month : `${month} y`);
        // No template in a template: Odoo's bundles lose the space in the inner one.
        const to = last.toFormat(`${month} y`);
        return `${from} - ${to}`;
    }

    get week() {
        if (this.model.scale !== "week") {
            return null;
        }
        return weekNumber(this.model.period.start);
    }

    move(step) {
        const { date, scale, range } = this.model.next;
        if (scale === "period") {
            const days = step * countDays(range[0], range[1].plus({ days: 1 }));
            return this.loadRange(range.map((day) => day.plus({ days })));
        }
        return this.model.load({ date: date.plus({ [`${scale}s`]: step }) });
    }

    /** Any other scale opens where the period starts, or today when that is in it. */
    loadRange([from, to]) {
        const now = DateTime.local();
        const date = now >= from.startOf("day") && now <= to.endOf("day") ? now : from;
        return this.model.load({ scale: "period", range: [from, to], date });
    }

    today() {
        const { range, scale } = this.model.next;
        if (scale === "period") {
            const from = DateTime.local().startOf("day");
            return this.loadRange([from, from.plus({ days: countDays(...range) })]);
        }
        return this.model.load({ date: DateTime.local() });
    }

    setScale(scale) {
        if (scale === "period") {
            return this.pickRange();
        }
        return this.model.load({ scale });
    }

    /** Starts with the days on the screen. */
    pickRange() {
        const { period } = this.model;
        this.addDialog(PanGanttRangeDialog, {
            range: [period.start, period.stop.minus({ days: 1 })],
            onChoose: (range) => this.loadRange(range),
        });
    }

    pickDate() {
        if (this.model.scale === "period") {
            return this.pickRange();
        }
        this.picker.open(this.titleRef.el, {
            pickerProps: {
                type: "date",
                value: this.model.date.startOf("day"),
                onSelect: (date) => {
                    this.picker.close();
                    this.model.load({ date });
                },
            },
        });
    }

    // --------------------------------------------------------------------------------------------- records

    open(record) {
        const canMove = this.model.canMove(record);
        this.addDialog(FormViewDialog, {
            resModel: this.props.resModel,
            resId: record.id,
            viewId: this.formViewId,
            title: this.model.getLabel(record, { path: [] }) || _t("Edit"),
            context: this.model.newContext(),
            preventEdit: !canMove,
            readonly: !canMove,
            onRecordSaved: () => this.model.load(),
            removeRecord: this.model.meta.canDelete && canMove ? () => this.remove(record) : undefined,
        });
    }

    /** An empty spot: choose what has no time yet, where the view says which, or make something new. */
    fill(row, start, stop) {
        const { model } = this;
        if (!model.canPlan) {
            return this.create(row, start, stop);
        }
        this.addDialog(SelectCreateDialog, {
            resModel: this.props.resModel,
            title: _t("Plan"),
            domain: model.planDomain(row),
            context: model.newContext(row),
            multiSelect: false,
            noCreate: !model.meta.canCreate,
            onSelected: async ([id]) => this.offer([id], await model.plan(id, row, start, stop)),
            onCreateEdit: () => this.create(row, start, stop),
        });
    }

    create(row, start, stop) {
        this.addDialog(
            FormViewDialog,
            {
                resModel: this.props.resModel,
                viewId: this.formViewId,
                title: _t("New"),
                context: this.model.newContext(row, start, stop),
                onRecordSaved: () => this.model.load(),
            },
            { onClose: () => this.model.load() }
        );
    }

    /** New from the button: the first day of the period, or today when that is in it. */
    createNew() {
        const { model } = this;
        const { period } = model;
        const today = DateTime.local();
        const day = today >= period.start && today < period.stop ? today : period.start;
        this.create(null, ...model.wholeDays(day.toMillis(), day.toMillis()));
    }

    async change(record, drop) {
        const { model } = this;
        const step = model.selection.ids.size > 1 && model.selection.ids.has(record.id) && model.stepOf(record, drop);
        if (step) {
            return this.moveSelected(record, step, drop);
        }
        const values = model.changes(record, drop);
        const extra = Object.keys(values).length && (await this.ask(record, _t("Change")));
        if (extra) {
            this.closeOffer?.();
            return this.offer([record.id], await model.save(record, values, extra));
        }
        model.putBack(record);
        return model.load();
    }

    /** One of the selected bars was dragged: all of them go, or none. */
    async moveSelected(record, step, { from, to }) {
        const { model } = this;
        const refuse = (message) => {
            model.putBack(record);
            this.notification.add(message, { type: "warning" });
        };
        // The dragged one as it was: a move by keyboard shows it at its new place already.
        const records = model.selectedRecords.map((other) => (other.id === record.id ? record : other));
        const fixed = records.filter((other) => !model.canMove(other)).length;
        if (fixed) {
            return refuse(_t("%(count)s of the %(total)s records cannot be moved.", { count: fixed, total: records.length }));
        }
        const inRow = new Set(from.records.map(({ id }) => id));
        if (from.key !== to.key && !records.every(({ id }) => id === record.id || inRow.has(id))) {
            return refuse(_t("Records of several rows can only move in time."));
        }
        const { ask, fields } = model.meta;
        const changes = records.map((other) => ({
            record: other,
            values: model.changes(other, { ...model.moved(other, step), from, to }),
            // What is selected, and nothing more: the first answer is the one that changes least.
            extra: this.mustAsk(other) ? { [ask]: fields[ask].selection[0][0] } : {},
        }));
        if (!changes.some(({ values }) => Object.keys(values).length)) {
            return model.putBack(record);
        }
        this.closeOffer?.();
        return this.offer(records.map(({ id }) => id), await model.saveAll(changes));
    }

    async link(first, second, on) {
        this.closeOffer?.();
        return this.offer([second.id], await this.model.link(first, second, on));
    }

    /** What the server thinks may have to follow a change, once, in a notification. Nothing moves without a click. */
    offer(ids, answer) {
        if (!answer?.message || status(this) === "destroyed") {
            return;
        }
        this.closeOffer?.();
        let isDone = false;
        this.closeOffer = this.notification.add(answer.message, {
            type: "warning",
            autocloseDelay: OFFER_DELAY,
            // Without a method there is nothing to do about it here: only something to know.
            buttons: answer.method
                ? [
                      {
                          name: answer.button || _t("Move Along"),
                          onClick: () => {
                              // It is still there for the second click of a double click.
                              if (isDone) {
                                  return;
                              }
                              isDone = true;
                              this.closeOffer();
                              return this.model.follow({ ids, ...answer });
                          },
                      },
                  ]
                : [],
        });
    }

    async copy(record, drop) {
        const { dateStart, dateStop } = this.model.meta;
        const values = this.model.changes(record, drop);
        // Both dates, as a model need not copy them.
        values[dateStart] = this.model.fromMillis(dateStart, drop.start);
        values[dateStop] = this.model.fromMillis(dateStop, drop.stop);
        return this.model.copy(record, values);
    }

    /** Cuts a record in two: at this moment, or without one asks where. */
    split(record, at) {
        const { model } = this;
        if (at !== undefined) {
            return model.split(record, at);
        }
        const middle = (record.start + record.stop) / 2;
        const byDay = model.grid !== "day" && model.cutAt(record, middle, true) !== null;
        const { dateStart, dateStop, fields } = model.meta;
        this.addDialog(PanGanttSplitDialog, {
            type: [dateStart, dateStop].some((name) => fields[name].type === "date") ? "date" : "datetime",
            at: DateTime.fromMillis(model.cutAt(record, middle, byDay)),
            canCut: (date) => Boolean(date && date.toMillis() > record.start && date.toMillis() < record.stop),
            onSplit: (date) => model.split(record, date.toMillis()),
        });
    }

    async remove(record) {
        const { ask } = this.model.meta;
        if (this.mustAsk(record)) {
            const extra = await this.ask(record, _t("Delete"));
            return extra && this.model.remove([record.id], { [ask]: extra[ask] });
        }
        return new Promise((resolve) => {
            this.addDialog(
                ConfirmationDialog,
                {
                    title: _t("Bye-bye, record!"),
                    body: deleteConfirmationMessage,
                    confirmLabel: _t("Delete"),
                    confirm: () => this.model.remove([record.id]),
                    cancelLabel: _t("No, keep it"),
                    cancel: () => {},
                },
                { onClose: resolve }
            );
        });
    }

    /** The records that are selected, of which some may be fixed. */
    async removeSelected() {
        const { model } = this;
        const records = model.selectedRecords;
        const free = records.filter((record) => model.canRemove(record));
        const ids = free.map(({ id }) => id);
        const asked = free.find((record) => this.mustAsk(record));
        if (asked) {
            const extra = await this.ask(asked, _t("Delete"));
            return extra && model.remove(ids, extra);
        }
        const numbers = { count: free.length, total: records.length };
        this.addDialog(ConfirmationDialog, {
            title: _t("Delete"),
            body:
                free.length === records.length
                    ? _t("Are you sure you want to delete these %(count)s records?", numbers)
                    : _t("Are you sure you want to delete %(count)s of the %(total)s records? The others cannot be deleted.", numbers),
            confirmLabel: _t("Delete"),
            confirm: () => model.remove(ids),
            cancel: () => {},
        });
    }

    onSelect() {
        const { ids, cells } = this.model.selection;
        this.selection.visible = Boolean(ids.size || cells.size);
        this.selection.nbSelected = ids.size;
        this.render();
    }

    get selectionProps() {
        const { model, selection } = this;
        const { ids, cells } = model.selection;
        const { dayStart, dayStop } = model.meta;
        return {
            reactive: selection,
            count: ids.size || cells.size,
            newCount: cells.size,
            canDelete: selection.visible && model.selectedRecords.some((record) => model.canRemove(record)),
            times: [dayStart, dayStop],
            buttons: ids.size ? this.selectionButtons : [],
            onButton: (button, ev) => this.onButton(button, [...ids], ev),
        };
    }

    mustAsk(record) {
        const { ask, askIf } = this.model.meta;
        return Boolean(ask && this.model.is(askIf, record));
    }

    /** The answer as values to write along; false when the user thinks better of it. */
    ask(record, title) {
        if (!this.mustAsk(record)) {
            return Promise.resolve({});
        }
        const { ask, fields } = this.model.meta;
        return new Promise((resolve) => {
            this.addDialog(
                PanGanttAskDialog,
                { title, options: fields[ask].selection, onChoose: (value) => resolve({ [ask]: value }) },
                { onClose: () => resolve(false) }
            );
        });
    }

    // --------------------------------------------------------------------------------------------- buttons

    get buttons() {
        return this.visibleButtons.filter(({ ofSelection }) => !ofSelection);
    }

    get selectionButtons() {
        return this.visibleButtons.filter(({ ofSelection }) => ofSelection);
    }

    get visibleButtons() {
        const context = { ...this.model.buttonContext };
        return this.props.archInfo.buttons.filter(
            ({ invisible }) => !invisible || !evaluateExpr(invisible, { context, ...context })
        );
    }

    async onButton({ clickParams }, resIds = [], ev = {}) {
        // Nor the second click of a double click, when the first one is done already.
        if (this.isBusy || ev.detail > 1) {
            return;
        }
        this.isBusy = true;
        let isClosed = false;
        try {
            await this.action.doActionButton({
                ...clickParams,
                resModel: this.props.resModel,
                resIds,
                context: this.model.buttonContext,
                buttonContext: {},
                // What an action or a wizard closes with: {infos: {pan_gantt_highlight: ids}}.
                onClose: (infos) => {
                    isClosed = true;
                    return this.model.load({ highlight: infos?.pan_gantt_highlight });
                },
            });
            // One that opened no dialog and closed nothing may have changed the records too.
            if (!isClosed && status(this) !== "destroyed") {
                await this.model.load();
            }
        } finally {
            this.isBusy = false;
        }
    }
}
