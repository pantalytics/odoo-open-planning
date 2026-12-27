// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { useExternalListener } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { useSetupAction } from "@web/search/action_hook";

const { DateTime } = luxon;
const KEY = "pan_gantt.last";

/** Whether the page was just loaded: only its first timeline can be the one somebody pressed F5 on. */
export const page = { isNew: true };

const write = ({ scale, date, range }) => ({
    scale,
    date: date && date.toISO(),
    range: range && range.map((day) => day.toISODate()),
});

function read(kept, scales) {
    const date = DateTime.fromISO(kept?.date || "");
    const range = kept?.range ? kept.range.map((day) => DateTime.fromISO(day)) : null;
    const isKnown = scales.includes(kept?.scale) && date.isValid && (kept.scale !== "period" || range?.length === 2);
    return isKnown ? { scale: kept.scale, date, range } : undefined;
}

/** The period to open on: that of Back in the browser, or that from before F5. From a menu there is none. */
export function recall({ globalState, resModel, archInfo: { scales } }) {
    const { isNew } = page;
    page.isNew = false;
    const last = isNew && JSON.parse(browser.sessionStorage.getItem(KEY) || "null");
    const isReload = last && last.resModel === resModel && last.path === browser.location.pathname;
    return read(globalState?.pan_gantt, scales) || (isReload ? read(last, scales) : undefined);
}

/** Keeps the period for recall(), with the other things the action remembers and until the page is loaded again. */
export function useMemory(getState, resModel) {
    useSetupAction({ getGlobalState: () => ({ pan_gantt: write(getState()) }) });
    useExternalListener(window, "pagehide", () => {
        const last = { ...write(getState()), resModel, path: browser.location.pathname };
        browser.sessionStorage.setItem(KEY, JSON.stringify(last));
    });
}
