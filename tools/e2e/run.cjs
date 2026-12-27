// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// A planner's week and what the employees see of it, with a mouse and on a phone. Makes its own people and shifts
// (their names end in RUN, which has to be new to the database), so run it on a database for testing. The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=planning node tools/e2e/run.cjs
// With all modules of this repository installed, and Odoo's demo data for admin's rights.
//   SHOTS=docs/screens: also writes the screenshots
const {BASE, RUN, Session, check, done, open, quit} = require("./lib.cjs");
const SHIFT = "pan.planning.shift";

// Monday, four weeks from now, so that nothing of somebody else is in the way. In UTC the wall clock of Amsterdam
// is one or two hours earlier.
const monday = new Date(Date.UTC(new Date().getUTCFullYear(), new Date().getUTCMonth(), new Date().getUTCDate()));
monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7) + 28);
const wall = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Amsterdam", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});
const at = (day, hour) => {
    const moment = new Date(monday.getTime() + (day * 24 + hour) * 3600000);
    const shown = Number(new Intl.DateTimeFormat("en-GB", {timeZone: "Europe/Amsterdam", hour: "2-digit", hour12: false}).format(moment));
    moment.setTime(moment.getTime() - ((shown - moment.getUTCHours() + 24) % 24) * 3600000);
    return moment.toISOString().slice(0, 19).replace("T", " ");
};
const clock = (utc) => wall.format(new Date(`${utc.replace(" ", "T")}Z`)).replace(/,/g, "");
const same = (got, wanted) => JSON.stringify(got) === JSON.stringify(wanted) || got;

(async () => {
    const admin = await new Session().login("admin");
    const user = async (name, ...rights) => {
        const login = `${name.toLowerCase()}-${RUN}`;
        const groups = await Promise.all(["base.group_user", ...rights].map((right) => admin.ref(right)));
        return admin.create("res.users", {
            name: `${name} ${RUN}`, login, password: login, email: `${login}@example.com`, tz: "Europe/Amsterdam",
            group_ids: [[6, 0, groups]],
        });
    };
    const company = (await admin.call("res.users", "read", [[(await admin.call("res.users", "search", [[["login", "=", "admin"]]]))[0]], ["company_id"]]))[0].company_id[0];
    const setting = (values) => admin.call("res.company", "write", [[company], values]);
    const before = (await admin.call("res.company", "read", [[company], ["pan_planning_change", "pan_planning_links", "pan_planning_link_act", "pan_planning_feed", "pan_planning_open_all"]]))[0];
    await setting({pan_planning_change: "swap", pan_planning_links: true, pan_planning_link_act: true, pan_planning_feed: true, pan_planning_open_all: false});
    const calendar = await admin.create("resource.calendar", {name: `40 hours ${RUN}`, tz: "Europe/Amsterdam"});
    const role = await admin.create("pan.planning.role", {name: `Bar ${RUN}`, color: 4});
    const me = await user("Planner", "pan_planning.group_planner", "sales_team.group_sale_salesman", "project.group_project_user", "hr_timesheet.group_hr_timesheet_approver");
    const people = {};
    for (const name of ["Anna", "Bram"]) {
        const employee = await admin.create("hr.employee", {
            name: `${name} ${RUN}`, user_id: await user(name), work_email: `${name.toLowerCase()}-${RUN}@example.com`,
            resource_calendar_id: calendar, tz: "Europe/Amsterdam",
        });
        people[name] = (await admin.get("hr.employee", employee, "resource_id"))[0];
        await admin.call("resource.resource", "write", [[people[name]], {pan_role_ids: [[6, 0, [role]]], tz: "Europe/Amsterdam"}]);
    }
    const planner = await new Session().login(`planner-${RUN}`);
    const ours = [["resource_id", "in", Object.values(people)]];
    const shifts = async (domain = ours) =>
        (await planner.call(SHIFT, "search_read", [domain, ["resource_id", "start", "stop", "state", "to_resend"]], {order: "start, id"}));
    const said = async (domain) =>
        (await shifts(domain)).map((s) => `${s.resource_id ? s.resource_id[1].split(" ")[0] : "Open"} ${clock(s.start)} - ${clock(s.stop).slice(4)}`);

    const u = await open(`planner-${RUN}`);
    const {page} = u;
    const clean = (screen = u) => screen.errors.splice(0).join(" | ") || true;
    const shot = async (name, screen = u) => {
        if (process.env.SHOTS) {
            await screen.settle(500);
            await screen.page.screenshot({path: `${process.env.SHOTS}/${name}.png`});
        }
    };
    const row = (name) => page.locator(".o_pan_gantt_row", {has: page.locator(".o_pan_gantt_name", {hasText: `${name} ${RUN}`})});
    const bars = (name) => row(name).locator(".o_pan_gantt_bar");
    const drag = async (from, to, steps = 8) => {
        await page.mouse.move(...from);
        await page.mouse.down();
        await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, {steps});
        await page.mouse.move(...to, {steps});
        await page.mouse.up();
        await u.settle(500);
    };
    const save = async () => {
        await u.dialog().locator(".o_form_button_save").click();
        await page.waitForSelector(".modal", {state: "detached"});
        await u.settle();
    };
    // The timeline of a week, with our people only.
    const timeline = async (scale = "week") => {
        await u.go("odoo/planning");
        await page.waitForSelector(".o_pan_gantt_grid");
        await page.locator(".o_searchview_input").pressSequentially(RUN);
        await page.locator(".o_searchview_autocomplete .o-dropdown-item", {hasText: RUN}).first().click();
        await page.locator(".o_facet_value", {hasText: RUN}).waitFor();
        await row("Anna").waitFor();
        // The same address again keeps the period it was on, as F5 does.
        await page.click(".o_pan_gantt_today");
        await page.click(".scale_button_selection");
        await page.click(`.o_scale_button_${scale}`);
        await page.waitForSelector(`.o_pan_gantt_scale_${scale}`);
        await u.settle();
    };
    const next = async (times) => {
        for (let n = 0; n < times; n++) {
            await page.click(".o_pan_gantt_next");
            await u.settle(100);
        }
        await u.settle();
    };
    let day = 0;
    let first = 0;
    const cell = async (name, index) => {
        const box = await row(name).locator(".o_pan_gantt_cells").boundingBox();
        day = box.width / 7;
        return [box.x + day * (index + first + 0.5), box.y + box.height / 2];
    };

    await check("E01", "the planner opens the app from its icon, with a row for everybody", async () => {
        await page.click(".o_navbar_apps_menu button");
        await page.click('.o_app[data-menu-xmlid="pan_planning.menu_root"]');
        await page.waitForSelector(".o_pan_gantt_grid");
        await shot("timeline-week-1440");
        await timeline();
        await next(4);
        // Where the week starts depends on the language: which column is our Monday.
        const names = await page.locator(".o_pan_gantt_head .o_pan_gantt_subtitle").allTextContents();
        first = names.indexOf("Mon");
        return (await row("Bram").count()) === 1 && first >= 0 && clean();
    });
    await check("E02", "drags over a free day: a shift at the working hours of the person", async () => {
        const [x, y] = await cell("Anna", 0);
        await drag([x - day * 0.3, y], [x + day * 0.3, y]);
        await u.dialog().locator(".o_field_widget[name=role_id] input").waitFor();
        await shot("shift-new-1440");
        await save();
        return same(await said(), ["Anna Mon 08:00 - 17:00"]) === true ? clean() : said();
    });
    await check("E03", "drags it a day further", async () => {
        const box = await bars("Anna").first().boundingBox();
        const from = [box.x + box.width / 2, box.y + box.height / 2];
        await drag(from, [from[0] + day, from[1]]);
        return same(await said(), ["Anna Tue 08:00 - 17:00"]);
    });
    await check("E04", "drags it to somebody else, and back with the keyboard", async () => {
        const box = await bars("Anna").first().boundingBox();
        const to = await cell("Bram", 1);
        await drag([box.x + box.width / 2, box.y + box.height / 2], to);
        const moved = await said();
        await bars("Bram").first().focus();
        await page.keyboard.press("Control+ArrowUp");
        await u.settle(600);
        return same([...moved, ...(await said())], ["Bram Tue 08:00 - 17:00", "Anna Tue 08:00 - 17:00"]);
    });
    await check("E05", "makes it an hour or more shorter at its end", async () => {
        const box = await bars("Anna").first().boundingBox();
        await drag([box.x + box.width - 3, box.y + box.height / 2], [box.x + box.width - 3 - day / 6, box.y + box.height / 2]);
        const [shift] = await shifts();
        const length = (new Date(shift.stop) - new Date(shift.start)) / 3600000;
        return (length < 9 && length > 2) || length;
    });
    await check("E06", "sees a double booking on the bar and in its details", async () => {
        await planner.create(SHIFT, {resource_id: people.Anna, start: at(1, 9), stop: at(1, 12)});
        await timeline();
        await next(4);
        const marked = await row("Anna").locator(".o_pan_gantt_mark").count();
        await bars("Anna").last().click();
        const text = await page.locator(".o_pan_gantt_popover").innerText();
        await shot("timeline-details-1440");
        await page.keyboard.press("Escape");
        return (marked === 2 && text.includes("Double Booked") && clean()) || `${marked} ${text}`;
    });
    await check("E07", "filters on conflicts", async () => {
        await planner.create(SHIFT, {resource_id: people.Bram, start: at(2, 8), stop: at(2, 17)});
        await page.click(".o_searchview_dropdown_toggler");
        await page.locator(".o_filter_menu .o_menu_item", {hasText: /^Conflicts$/}).click();
        await page.keyboard.press("Escape");
        await u.settle();
        const got = [await bars("Anna").count(), await bars("Bram").count()];
        return same(got, [2, 0]) === true ? clean() : got;
    });
    await check("E08", "copies last week with one button, and a second time nothing", async () => {
        await timeline();
        await next(5);
        const press = async () => {
            await page.click("button[name=action_copy_previous_week]");
            const note = page.locator(".o_notification").last();
            await note.waitFor();
            const text = await note.innerText();
            await page.locator(".o_notification_close").last().click();
            await u.settle();
            return text.trim();
        };
        const one = await press();
        const shown = (await bars("Anna").count()) + (await bars("Bram").count());
        const two = await press();
        const total = (await shifts()).length;
        return same([one.includes("3 shifts copied"), shown, two.includes("Nothing to copy"), total], [true, 3, true, 6]) === true ? clean() : [one, shown, two, total];
    });
    const mails = (name) => admin.count("mail.mail", [["email_to", "=", `${name}-${RUN}@example.com`]]);
    const publish = async () => {
        await page.click(".o_control_panel button[name=action_publish]");
        await u.dialog().locator("button[name=action_publish]").waitFor();
        await u.settle();
    };
    await check("E09", "publishes the week: one mail per person", async () => {
        await timeline();
        await next(4);
        await publish();
        const text = await u.dialog().innerText();
        await shot("publish-1440");
        await u.dialog().locator("button[name=action_publish]").click();
        await page.waitForSelector(".modal", {state: "detached"});
        await u.settle(500);
        const drafts = await page.locator(`.o_pan_gantt_bar_dashed`).count();
        const states = (await shifts([...ours, ["start", "<", at(7, 0)]])).map((s) => s.state);
        const got = [await mails("anna"), await mails("bram"), states.every((s) => s === "published"), drafts];
        return same(got, [1, 1, true, 0]) === true ? clean() : [...got, text];
    });
    await check("E10", "a change after that is marked, until it is sent", async () => {
        const box = await bars("Bram").first().boundingBox();
        const from = [box.x + box.width / 2, box.y + box.height / 2];
        await drag(from, [from[0] + day, from[1]]);
        const marked = await planner.count(SHIFT, [...ours, ["to_resend", "=", true]]);
        await publish();
        await u.dialog().locator("button[name=action_publish]").click();
        await page.waitForSelector(".modal", {state: "detached"});
        await u.settle(500);
        const left = await planner.count(SHIFT, [...ours, ["to_resend", "=", true]]);
        const got = [marked, left, await mails("anna"), await mails("bram")];
        return same(got, [1, 0, 1, 2]) === true ? clean() : got;
    });
    await check("E11", "repeats a shift from its form", async () => {
        await next(4);
        const [x, y] = await cell("Bram", 0);
        await drag([x - day * 0.3, y], [x + day * 0.3, y]);
        const form = u.dialog();
        await form.locator(".o_field_widget[name=is_repeated] input").check();
        await form.locator(".o_field_widget[name=repeat_type] select, .o_field_widget[name=repeat_type] input").first().waitFor();
        const type = form.locator(".o_field_widget[name=repeat_type]");
        if (await type.locator("select").count()) {
            await type.locator("select").selectOption({label: "Number of Shifts"});
        } else {
            await type.locator("input").first().click();
            await page.locator(".o_select_menu_item", {hasText: "Number of Shifts"}).click();
        }
        await form.locator(".o_field_widget[name=repeat_number] input").fill("4");
        await shot("repeat-1440");
        await save();
        const made = await said([["repeat_id", "!=", false], ["resource_id", "=", people.Bram]]);
        return same(made, Array(4).fill("Bram Mon 08:00 - 17:00")) === true ? clean() : made;
    });
    await check("E12", "moves one of them: asks for this one or the later ones too", async () => {
        await next(1);
        const box = await bars("Bram").first().boundingBox();
        const from = [box.x + box.width / 2, box.y + box.height / 2];
        await drag(from, [from[0] + day, from[1]]);
        await shot("repeat-ask-1440");
        await page.check('.modal input[value="later"]');
        await page.click(".o_pan_gantt_choose");
        await u.settle(800);
        const now = await said([["repeat_id", "!=", false], ["resource_id", "=", people.Bram]]);
        return same(now, ["Bram Mon 08:00 - 17:00", ...Array(3).fill("Bram Tue 08:00 - 17:00")]) === true ? clean() : now;
    });
    await check("E13", "deletes this one and the later ones", async () => {
        await bars("Bram").first().click();
        await page.click(".o_pan_gantt_delete");
        await page.check('.modal input[value="later"]');
        await page.click(".o_pan_gantt_choose");
        await u.settle(800);
        const left = (await said([["repeat_id", "!=", false], ["resource_id", "=", people.Bram]])).length;
        return left === 1 ? clean() : left;
    });
    await check("E14", "goes to an open shift row and the other screens without an error", async () => {
        const menus = await (await planner.fetch("/web/webclient/load_menus")).json();
        const below = (id) => (menus[id].children.length ? menus[id].children.flatMap(below) : [menus[id]]);
        const root = Object.values(menus).find((menu) => menu.xmlid === "pan_planning.menu_root");
        const wrong = [];
        for (const menu of below(root.id)) {
            await u.go(`odoo/action-${menu.actionID}`);
            await page.waitForSelector(".o_action_manager .o_view_controller");
            const errors = clean();
            if (errors !== true) {
                wrong.push(`${menu.name}: ${errors}`);
            }
        }
        return wrong.length ? wrong : true;
    });

    const open1 = await planner.create(SHIFT, {role_id: role, start: at(4, 8), stop: at(4, 17), note: "Bring keys"});
    const wizard = await planner.create("pan.planning.publish", {shift_ids: [[6, 0, [open1]]]});
    await planner.call("pan.planning.publish", "action_publish", [[wizard]]);
    const phone = await open(`anna-${RUN}`, {phone: true});
    await check("E15", "Anna sees her own published shifts on her phone, and nothing of the others", async () => {
        await phone.go("odoo/my-schedule");
        const text = await phone.page.locator(".o_action_manager").innerText();
        await shot("my-schedule-390", phone);
        const wide = await phone.page.evaluate(() => document.documentElement.scrollWidth);
        const cards = await phone.page.locator(".o_kanban_record:not(.o_kanban_ghost)").count();
        return (cards === 2 && !text.includes("Bram") && wide <= 390 && clean(phone)) || [cards, wide, text];
    });
    await check("E16", "she takes an open shift", async () => {
        await phone.go("odoo/open-shifts");
        await shot("open-shifts-390", phone);
        await phone.page.locator("button[name=action_take]").first().tap();
        await phone.settle(600);
        const who = (await planner.get(SHIFT, open1, "resource_id"))[0];
        return (who === people.Anna && clean(phone)) || who;
    });
    await check("E17", "she asks to swap it, Bram takes it", async () => {
        await phone.go("odoo/my-schedule");
        await phone.page.locator(".o_kanban_record", {hasText: "Bring keys"}).locator("button[name=action_ask_swap]").tap();
        await phone.settle(600);
        const bram = await open(`bram-${RUN}`, {phone: true});
        await bram.go("odoo/open-shifts");
        await bram.page.locator(".o_kanban_record", {hasText: "Bring keys"}).locator("button[name=action_take]").tap();
        await bram.settle(600);
        const who = (await planner.get(SHIFT, open1, "resource_id"))[0];
        return (who === people.Bram && clean(bram)) || who;
    });
    await check("E18", "the planner's menus are not there for her, and neither is the planner's timeline", async () => {
        const anna = await new Session().login(`anna-${RUN}`);
        const menus = await (await anna.fetch("/web/webclient/load_menus")).json();
        const root = Object.values(menus).find((menu) => menu.xmlid === "pan_planning.menu_root");
        const names = root.children.map((id) => menus[id].name);
        await phone.go("odoo/planning");
        const others = await phone.page.locator(".o_pan_gantt_name", {hasText: "Bram"}).count();
        const buttons = await phone.page.locator(".o_pan_gantt_new, button[name=action_publish]").count();
        return same([names, others, buttons], [["My Schedule", "Open Shifts"], 0, 0]) === true ? clean(phone) : [names, others, buttons];
    });
    await check("E19", "a link without a login shows the schedule, until it is withdrawn", async () => {
        const link = await planner.create("pan.planning.link", {resource_id: people.Anna});
        const url = await planner.get("pan.planning.link", link, "url");
        const guest = await open(null, {phone: true});
        const path = new URL(url).pathname.slice(1);
        await guest.go(path);
        const cards = await guest.page.locator(".o_pan_planning_shift").count();
        await shot("schedule-link-390", guest);
        const errors = clean(guest);
        await planner.call("pan.planning.link", "action_withdraw", [[link]]);
        const after = (await fetch(`${BASE}/${path}`)).status;
        return same([cards, after, errors], [2, 404, true]);
    });
    await check("E20", "the planner opens the same timeline on a phone, and a tap shows the details", async () => {
        const hand = await open(`planner-${RUN}`, {phone: true});
        await hand.go("odoo/planning");
        await hand.page.waitForSelector(".o_pan_gantt_grid");
        await hand.page.click(".scale_button_selection");
        await hand.still();
        await hand.page.click(".o_scale_button_week");
        for (let n = 0; n < 4; n++) {
            await hand.page.click(".o_pan_gantt_next");
            await hand.settle(100);
        }
        const [mine] = await shifts([["resource_id", "=", people.Anna]]);
        const bar = hand.page.locator(`.o_pan_gantt_bar[data-id="${mine.id}"]`);
        await hand.page.evaluate(() => (document.querySelector(".o_pan_gantt_scroller").scrollTop = 0));
        for (let n = 0; n < 20 && !(await bar.count()); n++) {
            await hand.page.evaluate(() => (document.querySelector(".o_pan_gantt_scroller").scrollTop += 300));
            await hand.settle(100);
        }
        await bar.scrollIntoViewIfNeeded();
        await hand.settle();
        await shot("timeline-week-390", hand);
        await bar.tap();
        const text = await hand.page.locator(".o_pan_gantt_popover").innerText();
        await shot("timeline-details-390", hand);
        await hand.close();
        return text.includes("Anna") || text;
    });

    await check("E21", "a change shows to her when it is published, not before", async () => {
        const [mine] = await shifts([["resource_id", "=", people.Anna], ["state", "=", "published"]]);
        const card = () => phone.page.locator(".o_kanban_record:not(.o_kanban_ghost)").first().innerText();
        await planner.call(SHIFT, "write", [[mine.id], {note: "Side door"}]);
        await phone.go("odoo/my-schedule");
        const early = await card();
        const send = await planner.create("pan.planning.publish", {shift_ids: [[6, 0, [mine.id]]]});
        await planner.call("pan.planning.publish", "action_publish", [[send]]);
        await phone.go("odoo/my-schedule");
        const late = await card();
        return same([early.includes("Side door"), late.includes("Side door")], [false, true]) === true ? clean(phone) : [early, late];
    });
    await check("E22", "asks before a published shift goes back to draft", async () => {
        const [mine] = await shifts([["resource_id", "=", people.Anna], ["state", "=", "published"]]);
        await u.go(`odoo/${SHIFT}/${mine.id}`);
        await page.click("button[name=action_reset_to_draft]");
        const text = await u.dialog().innerText();
        await page.locator(".modal .btn-secondary").first().click();
        await u.settle();
        const state = await planner.get(SHIFT, mine.id, "state");
        return (text.includes("until you publish") && state === "published" && clean()) || [text, state];
    });
    await check("E23", "a move that cannot be saved goes back, a drop outside the timeline moves nothing", async () => {
        await timeline();
        await next(4);
        const from = async () => {
            const box = await bars("Anna").first().boundingBox();
            return [box.x + box.width / 2, box.y + box.height / 2];
        };
        const place = await from();
        const stored = await said();
        await page.route("**/web/dataset/call_kw/**", (route) => route.abort());
        await drag(place, [place[0] + 2 * day, place[1]]);
        const [x] = await from();
        await page.unroute("**/web/dataset/call_kw/**");
        await timeline();
        await next(4);
        await drag(await from(), [place[0], 20]);
        clean();
        return same([Math.round(x - place[0]), await said()], [0, stored]);
    });
    await check("E28", "on two screens: what somebody else changed meanwhile is not dragged over", async () => {
        await timeline();
        await next(4);
        const [mine] = await shifts([["resource_id", "=", people.Anna]]);
        const box = await page.locator(`.o_pan_gantt_bar[data-id="${mine.id}"]`).boundingBox();
        const other = await open(`planner-${RUN}`);
        await other.go(`odoo/${SHIFT}/${mine.id}`);
        await other.page.locator(".o_field_widget[name=resource_id] input").fill(`Bram ${RUN}`);
        await other.page.locator(".o-autocomplete--dropdown-item", {hasText: `Bram ${RUN}`}).first().click();
        await other.page.locator(".o_form_button_save").click();
        await other.settle(500);
        await other.close();
        const from = [box.x + box.width / 2, box.y + box.height / 2];
        await drag(from, [from[0] + day, from[1]]);
        await shot("changed-meanwhile-1440");
        const text = await page.locator(".modal, .o_notification").last().innerText();
        const [now] = await shifts([["id", "=", mine.id]]);
        const shown = await row("Bram").locator(`.o_pan_gantt_bar[data-id="${mine.id}"]`).count();
        await planner.call(SHIFT, "write", [[mine.id], {resource_id: people.Anna}]);
        clean();
        return same([text.includes("Somebody changed this"), now.resource_id[0], now.start, shown], [true, people.Bram, mine.start, 1]);
    });
    await check("E29", "somebody whose shifts are weeks away sees them on a desk too", async () => {
        const desk = await open(`anna-${RUN}`);
        await desk.go("odoo/my-schedule");
        const cards = await desk.page.locator(".o_kanban_record:not(.o_kanban_ghost)").count();
        await shot("my-schedule-1440", desk);
        const errors = clean(desk);
        await desk.close();
        return (cards > 0 && errors) || cards;
    });
    // From here what the modules for Time Off, Projects and Sales add.
    await check("E24", "time off that is asked for is on the timeline, lighter, and no conflict", async () => {
        const type = await admin.create("hr.leave.type", {name: `Leave ${RUN}`, requires_allocation: false, leave_validation_type: "hr"});
        const [bram] = await admin.call("hr.employee", "search", [[["name", "=", `Bram ${RUN}`]]]);
        const when = at(3, 8).slice(0, 10);
        const leave = await admin.create("hr.leave", {employee_id: bram, holiday_status_id: type, request_date_from: when, request_date_to: when});
        await timeline();
        await next(4);
        const asked = [await row("Bram").locator(".o_pan_gantt_closed_light").count(), await row("Bram").locator(".o_pan_gantt_mark").count()];
        await shot("time-off-asked-1440");
        await admin.call("hr.leave", "action_approve", [[leave]]);
        await timeline();
        await next(4);
        const approved = [await row("Bram").locator(".o_pan_gantt_closed_light").count(), await row("Bram").locator(".o_pan_gantt_mark").count()];
        return same([asked, approved], [[1, 0], [0, 1]]) === true ? clean() : [asked, approved];
    });
    await check("E25", "a service that was sold is planned from the list, and is gone when all its hours are", async () => {
        const hour = await admin.ref("uom.product_uom_hour");
        const service = await admin.create("product.product", {name: `Catering ${RUN}`, type: "service", uom_id: hour, pan_is_planned: true, pan_planning_role_id: role});
        const partner = await admin.create("res.partner", {name: `Customer ${RUN}`});
        const order = await admin.create("sale.order", {partner_id: partner, user_id: me, order_line: [[0, 0, {product_id: service, product_uom_qty: 8}]]});
        await admin.call("sale.order", "action_confirm", [[order]]);
        await u.go(`odoo/action-${await admin.ref("pan_planning_sale.action_to_plan")}`);
        const line = page.locator(".o_data_row", {hasText: `Catering ${RUN}`});
        await line.waitFor();
        await shot("to-plan-1440");
        await line.locator("button[name=action_pan_plan]").click();
        await u.dialog().locator(".o_field_widget[name=sale_line_id]").waitFor();
        await u.dialog().locator(".o_field_widget[name=resource_id] input").fill(`Bram ${RUN}`);
        await page.locator(".o-autocomplete--dropdown-item", {hasText: `Bram ${RUN}`}).first().click();
        await u.settle();
        await shot("plan-sold-1440");
        await save();
        const left = await line.count();
        const [planned] = await planner.call(SHIFT, "search_read", [[["sale_order_id", "=", order]], ["start", "allocated_hours"]]);
        const later = new Date(`${planned.start.replace(" ", "T")}Z`) > new Date() && planned.allocated_hours === 8;
        await u.go(`odoo/sales/${order}`);
        const button = await page.locator("button[name=action_pan_shifts]").innerText();
        await shot("order-1440");
        return same([left, later, button.replace(/\s+/g, " ").trim()], [0, true, "08:00 / 08:00 Planned"]) === true ? clean() : [left, planned, button];
    });
    await check("E42", "Auto Plan gives an open shift to who is free, says so, and Undo opens it again", async () => {
        await admin.call("resource.resource", "write", [[people.Bram], {pan_role_ids: [[5]]}]);
        const free = await planner.create(SHIFT, {role_id: role, note: RUN, start: at(11, 8), stop: at(11, 17)});
        await u.go("odoo/planning");
        await page.waitForSelector(".o_pan_gantt_grid");
        await page.locator(".o_searchview_input").pressSequentially(`Bar ${RUN}`);
        await page.locator(".o_searchview_autocomplete .o-dropdown-item", {hasText: "Role"}).first().click();
        await page.locator(".o_facet_value", {hasText: RUN}).waitFor();
        await page.click(".o_pan_gantt_today");
        await next(5);
        await page.locator("button[name=action_auto_plan], .o_pan_gantt button:has-text('Auto Plan'), .o_control_panel button:has-text('Auto Plan')").first().click();
        const notification = page.locator(".o_notification", {hasText: "planned:"});
        await notification.waitFor();
        const text = await notification.locator(".o_notification_content").innerText();
        await shot("auto-plan-1440");
        const given = await planner.get(SHIFT, free, "resource_id");
        await notification.locator("button", {hasText: "Undo"}).click();
        await page.locator(".o_notification", {hasText: "undone:"}).waitFor();
        await u.settle();
        const back = await planner.get(SHIFT, free, "resource_id");
        const title = await page.locator(".o_pan_gantt_grid").count();
        await admin.call("resource.resource", "write", [[people.Bram], {pan_role_ids: [[6, 0, [role]]]}]);
        return same([text, given && given[0], back, title], ["Shifts planned: 1.", people.Anna, false, 1]) === true ? clean() : [text, given, back, title];
    });
    await check("E43", "Auto Plan makes the shifts of an order, from the order and from To Plan", async () => {
        const hour = await admin.ref("uom.product_uom_hour");
        const service = await admin.create("product.product", {name: `Party ${RUN}`, type: "service", uom_id: hour, pan_is_planned: true, pan_planning_role_id: role});
        const partner = await admin.create("res.partner", {name: `Guest ${RUN}`});
        const orders = [];
        for (const quantity of [12, 8]) {
            orders.push(await admin.create("sale.order", {partner_id: partner, user_id: me, commitment_date: at(14, 12), order_line: [[0, 0, {product_id: service, product_uom_qty: quantity}]]}));
        }
        await admin.call("sale.order", "action_confirm", [orders]);
        await u.go(`odoo/sales/${orders[0]}`);
        await page.locator("button[name=action_pan_auto_plan]").click();
        await page.locator(".o_notification", {hasText: "Shifts planned: 2."}).waitFor();
        await page.locator("button[name=action_pan_auto_plan]").waitFor({state: "detached"});
        await shot("order-auto-plan-1440");
        await u.go(`odoo/action-${await admin.ref("pan_planning_sale.action_to_plan")}`);
        const line = page.locator(".o_data_row", {hasText: `Party ${RUN}`});
        await line.locator(".o_list_record_selector").click();
        await page.locator("button[name=action_pan_auto_plan]").first().click();
        await page.locator(".o_notification", {hasText: "Shifts planned: 1."}).waitFor();
        await line.waitFor({state: "detached"});
        await shot("to-plan-auto-plan-1440");
        const hours = [];
        for (const order of orders) {
            hours.push(await planner.get("sale.order", order, "pan_planned_hours"));
        }
        return same(hours, [12, 8]) === true ? clean() : hours;
    });
    await check("E26", "a shift for a task counts on the task, and she sees the task", async () => {
        const project = await admin.create("project.project", {name: `Extension ${RUN}`, privacy_visibility: "employees"});
        const task = await admin.create("project.task", {name: `Roof ${RUN}`, project_id: project});
        const planned = await planner.create(SHIFT, {resource_id: people.Anna, start: at(3, 8), stop: at(3, 17), task_id: task});
        const send = await planner.create("pan.planning.publish", {shift_ids: [[6, 0, [planned]]]});
        await planner.call("pan.planning.publish", "action_publish", [[send]]);
        await u.go(`odoo/project/${project}/tasks/${task}`);
        const button = await page.locator("button[name=action_pan_shifts]").innerText();
        await shot("task-1440");
        await phone.go("odoo/my-schedule");
        const text = await phone.page.locator(".o_action_manager").innerText();
        await shot("my-schedule-task-390", phone);
        return (button.includes("08:00") && text.includes(`Roof ${RUN}`) && clean() === true && clean(phone)) || [button, text];
    });
    await check("E60", "Anna puts her schedule in her own calendar app, and it follows what is published", async () => {
        await phone.go("odoo/my-schedule");
        await phone.page.locator("button[name=action_add_to_calendar]").first().tap();
        await phone.dialog().locator("[name=url]").waitFor();
        await shot("add-to-calendar-390", phone);
        const address = await phone.dialog().locator("[name=url]").innerText();
        const path = new URL(address.match(/http\S+\.ics/)[0]).pathname;
        const read = async () => (await fetch(BASE + path)).text();
        const before = (await read()).split("BEGIN:VEVENT").length - 1;
        const more = await planner.create(SHIFT, {resource_id: people.Anna, role_id: role, start: at(5, 8), stop: at(5, 17), note: "For the app"});
        const quiet = (await read()).includes("For the app");
        const send = await planner.create("pan.planning.publish", {shift_ids: [[6, 0, [more]]]});
        await planner.call("pan.planning.publish", "action_publish", [[send]]);
        const told = (await read()).includes("For the app");
        await phone.dialog().locator("button[name=action_withdraw]").tap();
        await phone.page.getByRole("button", {name: "Ok", exact: true}).tap();
        await phone.settle(600);
        const after = (await fetch(BASE + path)).status;
        return same([before > 0, quiet, told, after, clean(phone)], [true, false, true, 404, true]);
    });
    await check("E61", "Tom, who has no login and no JavaScript, takes a shift and asks to swap it", async () => {
        const tom = await admin.create("hr.employee", {
            name: `Tom ${RUN}`, work_email: `tom-${RUN}@example.com`, resource_calendar_id: calendar, tz: "Europe/Amsterdam",
        });
        const resource = (await admin.get("hr.employee", tom, "resource_id"))[0];
        await admin.call("resource.resource", "write", [[resource], {pan_role_ids: [[6, 0, [role]]], tz: "Europe/Amsterdam"}]);
        const free = await planner.create(SHIFT, {role_id: role, start: at(6, 8), stop: at(6, 17), note: "For Tom"});
        const send = await planner.create("pan.planning.publish", {shift_ids: [[6, 0, [free]]]});
        await planner.call("pan.planning.publish", "action_publish", [[send]]);
        const link = await planner.create("pan.planning.link", {resource_id: resource});
        const guest = await open(null, {phone: true, js: false});
        await guest.go(new URL(await planner.get("pan.planning.link", link, "url")).pathname.slice(1));
        await shot("schedule-link-open-390", guest);
        const card = guest.page.locator(".o_pan_planning_shift", {hasText: "For Tom"});
        const answer = guest.page.locator(".o_pan_planning_answer");
        await card.locator("button", {hasText: "Take"}).tap();
        const taken = await answer.innerText();
        const who = (await planner.get(SHIFT, free, "resource_id"))[0];
        // For a moment the page takes no tap, so that a hurried one does not take the next shift.
        await guest.page.waitForTimeout(1800);
        await card.locator("button", {hasText: "Ask to Swap"}).tap();
        await answer.waitFor();
        const swap = await planner.get(SHIFT, free, "swap_requested");
        await card.locator("button", {hasText: "Keep"}).waitFor();
        await guest.page.waitForTimeout(1800);
        await guest.page.locator(".o_pan_planning_calendar button").first().tap();
        await guest.page.locator("#pan_planning_feed").waitFor();
        await shot("schedule-link-act-390", guest);
        return same([taken.startsWith("This shift is yours now."), who === resource, swap, clean(guest)], [true, true, true, true]);
    });
    await check("E27", "the menus and the public page speak Dutch to who does", async () => {
        const wizard = await admin.create("base.language.install", {lang_ids: [[6, 0, await admin.call("res.lang", "search", [[["code", "=", "nl_NL"]]], {context: {active_test: false}})]], overwrite: true});
        await admin.call("base.language.install", "lang_install", [[wizard]]);
        const people2 = await admin.call("res.users", "search", [[["login", "in", [`planner-${RUN}`, `anna-${RUN}`]]]]);
        await admin.call("res.users", "write", [people2, {lang: "nl_NL"}]);
        const link = await planner.create("pan.planning.link", {resource_id: people.Anna});
        const guest = await open(null, {phone: true});
        await guest.go(new URL(await planner.get("pan.planning.link", link, "url")).pathname.slice(1));
        const title = await guest.page.title();
        await shot("nl-schedule-link-390", guest);
        await phone.go("odoo/my-schedule");
        await shot("nl-my-schedule-390", phone);
        await timeline();
        await next(4);
        await shot("nl-timeline-week-1440");
        await publish();
        await shot("nl-publish-1440");
        const text = await u.dialog().innerText();
        await page.keyboard.press("Escape");
        return (title.includes("Rooster") && text.includes("Publiceren") && clean() === true && clean(phone)) || [title, text];
    });

    const old = await admin.call(SHIFT, "search", [["|", ["resource_id", "in", Object.values(people)], ["role_id", "=", role]]]);
    await admin.call(SHIFT, "unlink", [old]);
    const employees = await admin.call("hr.employee", "search", [[["name", "ilike", RUN]]]);
    await admin.call("hr.employee", "action_archive", [employees]);
    await admin.call("pan.planning.role", "action_archive", [[role]]);
    await setting({pan_planning_change: before.pan_planning_change, pan_planning_links: before.pan_planning_links, pan_planning_link_act: before.pan_planning_link_act, pan_planning_feed: before.pan_planning_feed, pan_planning_open_all: before.pan_planning_open_all});
    await quit();
    done();
})().catch(async (error) => {
    console.log(`FAIL the script stopped: ${String(error.stack || error).slice(0, 600)}`);
    process.exitCode = 1;
    await quit();
});
