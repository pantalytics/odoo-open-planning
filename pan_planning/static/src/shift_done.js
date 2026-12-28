// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { browser } from "@web/core/browser/browser";
import { rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";

// Longer than somebody in a hurry waits before a second tap.
const WAIT = 1500;
const CLASS = "o_pan_planning_wait";
const BUTTON = /\/pan\.planning\.schedule\/action_(take|ask_swap|keep|give_back)$/;
const calls = new Set();
let last = 0;

/** Nothing on the screen can be tapped (shift_done.scss) until ``end``, or a later start, says so. */
function start() {
    last++;
    document.body.classList.add(CLASS);
}

function end(wait) {
    const mine = last;
    browser.setTimeout(() => {
        if (mine === last) {
            document.body.classList.remove(CLASS);
        }
    }, wait);
}

// From the tap on, not from the answer: a second tap would open the card behind the button that waits.
rpcBus.addEventListener("RPC:REQUEST", ({ detail }) => {
    if (BUTTON.test(detail.url)) {
        calls.add(detail.data.id);
        start();
    }
});
rpcBus.addEventListener("RPC:RESPONSE", ({ detail }) => {
    if (calls.delete(detail.data.id)) {
        end(detail.error ? 0 : WAIT);
    }
});

/**
 * Tell which shift was taken, given back or is up for a swap, and read the screen again. The next shift, or another
 * button, comes under the finger then: for a moment they do nothing.
 */
export async function showShiftDone(env, { params }, options) {
    const { action, notification } = env.services;
    start();
    notification.add(`${params.title} ${params.message}`, { type: "success" });
    try {
        await action.doAction({ type: "ir.actions.act_window_close" }, options);
    } finally {
        end(WAIT);
    }
}

registry.category("actions").add("pan_planning.shift_done", showShiftDone);
