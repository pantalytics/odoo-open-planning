// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";

// Longer than somebody in a hurry waits before a second tap.
const WAIT = 1500;
const CLASS = "o_pan_planning_wait";
let last = 0;

/**
 * Tell which shift was taken, given back or is up for a swap, and read the screen again. The next shift, or another
 * button, comes under the finger then: for a moment they do nothing (shift_done.scss).
 */
export async function showShiftDone(env, { params }, options) {
    const { action, notification } = env.services;
    const mine = ++last;
    document.body.classList.add(CLASS);
    notification.add(`${params.title} ${params.message}`, { type: "success" });
    try {
        await action.doAction({ type: "ir.actions.act_window_close" }, options);
    } finally {
        browser.setTimeout(() => {
            if (mine === last) {
                document.body.classList.remove(CLASS);
            }
        }, WAIT);
    }
}

registry.category("actions").add("pan_planning.shift_done", showShiftDone);
