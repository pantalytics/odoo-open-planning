// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

// Long enough to read what is left, and to think better of it.
const DELAY = 15000;

/** How many shifts Auto Plan gave to somebody, with a button to see them and one to undo it. */
export function showAutoPlan(env, { params }) {
    const { action, notification, orm } = env.services;
    const { message, type, show, undo, next } = params;
    const buttons = [];
    let close = () => {};
    if (show) {
        buttons.push({
            name: _t("View"),
            onClick: () => {
                close();
                return action.doAction(show);
            },
        });
    }
    if (undo) {
        let isBusy = false;
        buttons.push({
            name: _t("Undo"),
            onClick: async () => {
                if (isBusy) {
                    return;
                }
                isBusy = true;
                close();
                const result = await orm.call("pan.planning.shift", "action_undo_auto_plan", [undo]);
                notification.add(result.message, { type: result.type });
                return action.doAction("soft_reload");
            },
        });
    }
    close = notification.add(message, { type, buttons, autocloseDelay: DELAY });
    return next;
}

registry.category("actions").add("pan_planning.auto_plan", showAutoPlan);
