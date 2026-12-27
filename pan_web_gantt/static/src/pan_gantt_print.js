// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { useComponent, useExternalListener } from "@odoo/owl";

/**
 * On paper there is no scrolling: every row has to be drawn before the browser makes its pages. It does that right
 * after beforeprint, without waiting for the next frame, on which Owl draws; so Owl is asked to draw at once.
 *
 * @param {Object} state gets isPrinting
 */
export function usePrinting(state) {
    const { scheduler } = useComponent().__owl__.app;
    const set = async (isPrinting) => {
        state.isPrinting = isPrinting;
        // Some steps, all before the browser goes on: the change is noticed, then rendered, then put on the page.
        for (let step = 0; step < 40; step++) {
            await Promise.resolve();
            scheduler.processTasks();
        }
    };
    useExternalListener(window, "beforeprint", () => set(true));
    useExternalListener(window, "afterprint", () => set(false));
}
