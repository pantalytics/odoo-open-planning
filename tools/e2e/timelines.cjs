// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The timelines of Project, Manufacturing and Time Off. Makes its own people and records, as run.cjs does, and wants
// the same database. The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=planning node tools/e2e/timelines.cjs
//   SHOTS=docs/screens: also writes the screenshots
const {RUN, Session, check, done, open, quit} = require("./lib.cjs");
const TASK = "project.task";
const WEEKS = 4;

// Monday, four weeks from now.
const monday = new Date();
monday.setUTCHours(0, 0, 0, 0);
monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7) + 7 * WEEKS);
const wall = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Amsterdam", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});
/** An hour on the clock of Amsterdam, as the database wants it. */
const at = (day, hour) => {
    const moment = new Date(monday.getTime() + (day * 24 + hour) * 3600000);
    const shown = Number(new Intl.DateTimeFormat("en-GB", {timeZone: "Europe/Amsterdam", hour: "2-digit", hour12: false}).format(moment));
    moment.setTime(moment.getTime() - ((shown - moment.getUTCHours() + 24) % 24) * 3600000);
    return moment.toISOString().slice(0, 19).replace("T", " ");
};
const day = (number) => at(number, 12).slice(0, 10);
const clock = (utc) => utc && wall.format(new Date(`${utc.replace(" ", "T")}Z`)).replace(/,/g, "");
const same = (got, wanted) => JSON.stringify(got) === JSON.stringify(wanted) || got;

(async () => {
    const admin = await new Session().login("admin");
    const ref = (xmlid) => admin.ref(xmlid);
    const people = {};
    const user = async (name, ...rights) => {
        const login = `${name.toLowerCase()}-tl-${RUN}`;
        const groups = await Promise.all(["base.group_user", ...rights].map(ref));
        people[name] = await admin.create("res.users", {
            name: `${name} ${RUN}`, login, password: login, email: `${login}@example.com`, tz: "Europe/Amsterdam",
            group_ids: [[6, 0, groups]],
        });
        return login;
    };
    const features = ["project.group_project_task_dependencies", "project.group_project_milestone"];
    const manager = await user("Manager", "project.group_project_manager", "mrp.group_mrp_user", "mrp.group_mrp_routings", ...features);
    const anna = await user("Anna", "project.group_project_user");
    const officer = await user("Officer", "hr_holidays.group_hr_holidays_user");
    await user("Bram", "project.group_project_user");
    const calendar = await admin.create("resource.calendar", {name: `40 hours tl ${RUN}`, tz: "Europe/Amsterdam"});
    const department = await admin.create("hr.department", {name: `Building ${RUN}`});
    const employees = {};
    for (const name of ["Anna", "Bram"]) {
        employees[name] = await admin.create("hr.employee", {
            name: `${name} ${RUN}`, user_id: people[name], department_id: department, resource_calendar_id: calendar, tz: "Europe/Amsterdam",
        });
    }
    const type = await admin.create("hr.leave.type", {name: `Surgery ${RUN}`, requires_allocation: false, leave_validation_type: "hr"});
    const leave = async (name, number, isApproved) => {
        const id = await admin.create("hr.leave", {
            employee_id: employees[name], holiday_status_id: type, request_date_from: day(number), request_date_to: day(number),
        });
        isApproved && (await admin.call("hr.leave", "action_approve", [[id]]));
    };
    await leave("Bram", 4, true);
    await leave("Anna", 10, false);

    const project = await admin.create("project.project", {
        name: `House ${RUN}`, allow_task_dependencies: true, allow_milestones: true, privacy_visibility: "employees",
        type_ids: [[0, 0, {name: "To Do"}], [0, 0, {name: "Done"}]],
    });
    await admin.call("project.milestone", "create", [[{name: "Roof on", deadline: day(3), project_id: project}]]);
    const other = await admin.create("project.project", {name: `Barn ${RUN}`, privacy_visibility: "employees", type_ids: [[0, 0, {name: "To Do"}]]});
    const task = (name, who, start, stop, values = {}) =>
        admin.create(TASK, {
            name, project_id: project, user_ids: [[6, 0, who.map((one) => people[one])]],
            pan_planned_start: start, date_deadline: stop, allocated_hours: 16, ...values,
        });
    const walls = await task("Walls", ["Anna"], at(0, 9), at(1, 17));
    const roof = await task("Roof", ["Bram"], at(2, 9), at(3, 17), {depend_on_ids: [[6, 0, [walls]]]});
    const paint = await task("Paint", [], false, false, {allocated_hours: 8});
    const floor = await task("Floor", [], false, false, {project_id: other, allocated_hours: 16});
    const read = async (id) => {
        const [found] = await admin.call(TASK, "read", [[id], ["pan_planned_start", "date_deadline", "user_ids", "pan_conflict"]]);
        const who = found.user_ids.map((one) => Object.keys(people).find((name) => people[name] === one));
        return [clock(found.pan_planned_start), clock(found.date_deadline), who.sort().join()];
    };

    const helpers = (u) => {
        const {page} = u;
        const row = (name) => page.locator(".o_pan_gantt_row", {has: page.locator(".o_pan_gantt_name", {hasText: name})});
        const bar = (id) => page.locator(`.o_pan_gantt_bar[data-id="${id}"]`);
        /** Where a day of a row is on the screen, 0.5 for noon on Monday. */
        const spot = async (name, column) => {
            // A week starts on Sunday or on Monday, by the language.
            const first = await page.locator(".o_pan_gantt_head .o_pan_gantt_column .o_pan_gantt_number").first().innerText();
            column += Number(first) === Number(day(0).slice(8)) ? 0 : 1;
            const box = await row(name).locator(".o_pan_gantt_cells").boundingBox();
            return [box.x + (box.width * column) / 7, box.y + box.height / 2];
        };
        const middle = async (id) => {
            const box = await bar(id).first().boundingBox();
            return [box.x + box.width / 2, box.y + box.height / 2];
        };
        const drag = async (from, to) => {
            await page.mouse.move(...from);
            await page.mouse.down();
            await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, {steps: 8});
            await page.mouse.move(...to, {steps: 8});
            await page.mouse.up();
            await u.settle(500);
        };
        const toWeek = async () => {
            await page.waitForSelector(".o_pan_gantt");
            // On a Sunday it is a week less where a week starts on Sunday.
            const numbers = page.locator(".o_pan_gantt_head .o_pan_gantt_column .o_pan_gantt_number");
            for (let n = 0; n <= WEEKS; n++) {
                const isThere = (await numbers.allInnerTexts()).some((number) => Number(number) === Number(day(0).slice(8)));
                if (n >= WEEKS - 1 && isThere) {
                    break;
                }
                await page.click(".o_pan_gantt_next");
                await u.settle(200);
            }
        };
        const shot = async (name) => {
            if (process.env.SHOTS) {
                if (name.endsWith("-phone")) {
                    await page.locator(".o_pan_gantt_bar").first().evaluate((bar) => bar.scrollIntoView({block: "nearest", inline: "center"}));
                }
                await u.settle(500);
                await page.screenshot({path: `${process.env.SHOTS}/${name}.png`});
            }
        };
        const clean = () => u.errors.splice(0).join(" | ") || true;
        return {row, bar, spot, middle, drag, toWeek, shot, clean};
    };
    const tasksOf = `odoo/project.project/${project}/action-project.act_project_project_2_project_task_all`;

    const u = await open(manager);
    const {page} = u;
    const {row, bar, spot, middle, drag, toWeek, shot, clean} = helpers(u);

    // ------------------------------------------------------------------------------------------------- project

    await check("E30", "the project manager finds the timeline of a project beside its other views", async () => {
        await u.go(tasksOf);
        await page.click(".o_switch_view.o_pan_gantt");
        await toWeek();
        if (!(await row(`Anna ${RUN}`).locator(".o_pan_gantt_bar", {hasText: "Walls"}).count())) {
            return "no bar on the row of Anna";
        }
        const flag = await page.locator(".o_pan_gantt_marks").innerText();
        const late = await page.locator(".o_pan_gantt_link_late").count();
        await shot("project-timeline");
        return clean() && same([flag.trim(), await page.locator(".o_pan_gantt_link").count(), late], ["Roof on", 1, 0]);
    });

    await check("E31", "chooses a task without dates for an empty spot of Anna", async () => {
        await page.mouse.click(...(await spot(`Anna ${RUN}`, 3.5)));
        await page.waitForSelector(".modal .o_data_row");
        const offered = await page.locator(".modal .o_data_row").count();
        await shot("project-timeline-plan");
        await page.locator(".modal .o_data_row", {hasText: "Paint"}).locator(".o_data_cell").first().click();
        await page.waitForSelector(".modal", {state: "detached"});
        await u.settle(500);
        return clean() && same([offered, ...(await read(paint))], [1, "Thu 09:00", "Thu 17:00", "Anna"]);
    });

    await check("E32", "drags the walls two days on: the roof stays, and says what is wrong", async () => {
        const [x, y] = await middle(walls);
        const width = (await row(`Anna ${RUN}`).locator(".o_pan_gantt_cells").boundingBox()).width / 7;
        await drag([x, y], [x + 2 * width, y]);
        const got = [...(await read(walls)), ...(await read(roof)), await bar(roof).locator(".o_pan_gantt_mark").count()];
        await bar(roof).click();
        const said = await page.locator(".o_pan_gantt_popover").innerText();
        await shot("project-timeline-conflict");
        await page.keyboard.press("Escape");
        return clean() && (same(got, ["Wed 09:00", "Thu 17:00", "Anna", "Wed 09:00", "Thu 17:00", "Bram", 1]) === true
            ? said.includes("Starts before Walls is done") || said : got);
    });

    await check("E33", "drags a task to somebody else", async () => {
        const [x] = await middle(paint);
        const [, y] = await spot(`Bram ${RUN}`, 0);
        await drag(await middle(paint), [x, y]);
        return clean() && same(await read(paint), ["Thu 09:00", "Thu 17:00", "Bram"]);
    });

    await check("E34", "on two screens: what somebody else changed meanwhile is not dragged over", async () => {
        await admin.call(TASK, "write", [[paint], {user_ids: [[6, 0, [people.Anna]]]}]);
        const [x, y] = await middle(paint);
        await drag([x, y], [x - 300, y]);
        const said = await page.locator(".modal, .o_notification").last().innerText();
        u.errors.splice(0);
        await page.keyboard.press("Escape");
        return (said.includes("Somebody changed this") || said) && same(await read(paint), ["Thu 09:00", "Thu 17:00", "Anna"]);
    });

    await check("E35", "the planned start is on the form, and the calendar draws the task from there", async () => {
        await u.go(`odoo/project.task/${roof}`);
        const start = await page.locator(".o_field_widget[name=pan_planned_start]").innerText();
        const conflict = await page.locator(".o_field_widget[name=pan_conflict]").innerText();
        await shot("project-task-form");
        await u.go(tasksOf);
        await page.click(".o_switch_view.o_calendar");
        await page.waitForSelector(".o_calendar_widget");
        for (let n = 0; n < 12 && !(await page.locator(`.fc-event[data-event-id="${roof}"]`).count()); n++) {
            await page.locator(".o_calendar_button_next").first().click();
            await u.settle(300);
        }
        const width = async (id) => (await page.locator(`.fc-event[data-event-id="${id}"]`).first().boundingBox()).width;
        const cell = (await page.locator(".fc-daygrid-day").first().boundingBox()).width;
        await shot("project-calendar");
        const days = Math.round((await width(roof)) / cell);
        return clean() && Boolean(start) && same([conflict.trim(), days], ["Starts before Walls is done", 2]);
    });

    await check("E36", "Anna has her own tasks on a timeline, per project, on her phone", async () => {
        const a = await open(anna, {phone: true});
        const h = helpers(a);
        await a.go("odoo/my-tasks");
        await a.page.locator(".o_cp_switch_buttons button, .o_switch_view.o_pan_gantt").first().click();
        await a.still();
        await a.page.locator(".o_switch_view.o_pan_gantt, .dropdown-item:has(.o_pan_gantt), .dropdown-item:has-text('Pan_gantt'), .dropdown-item:has-text('Gantt')").first().click().catch(() => {});
        await h.toWeek();
        const shown = await a.page.locator(".o_pan_gantt_bar").count();
        await h.shot("project-timeline-phone");
        const names = await a.page.locator(".o_pan_gantt_name").allInnerTexts();
        const said = h.clean();
        await a.close();
        return said && (names.some((name) => name.includes(`House ${RUN}`)) || names) && (shown === 2 || shown);
    });

    await check("E41", "a task of 16 hours takes two days, and more where somebody is away: there it says so", async () => {
        await u.go(`odoo/project.project/${other}/action-project.act_project_project_2_project_task_all`);
        await page.click(".o_switch_view.o_pan_gantt");
        await toWeek();
        await page.mouse.click(...(await spot(`Bram ${RUN}`, 3.5)));
        await page.locator(".modal .o_data_row", {hasText: "Floor"}).locator(".o_data_cell").first().click();
        await page.waitForSelector(".modal", {state: "detached"});
        await u.settle(500);
        // Bram is off on Friday.
        const times = await read(floor);
        const marks = await bar(floor).locator(".o_pan_gantt_mark").count();
        await bar(floor).first().click();
        const said = await page.locator(".o_pan_gantt_popover").innerText();
        await shot("project-timeline-leave");
        await page.keyboard.press("Escape");
        const wanted = [Number(day(4).slice(5, 7)), Number(day(4).slice(8))];
        return clean() && (same([...times, marks > 0], ["Thu 09:00", "Mon 17:00", "Bram", true]) === true
            ? (said.includes("On Leave") && wanted.every((part) => said.includes(String(part))) && !said.includes("Surgery")) || said
            : [...times, marks]);
    });

    // ------------------------------------------------------------------------------------------- manufacturing

    const [saw, spray] = await Promise.all(["Saw", "Paint"].map((name) =>
        admin.create("mrp.workcenter", {name: `${name} ${RUN}`, resource_calendar_id: calendar, time_start: 0, time_stop: 0})));
    const product = await admin.create("product.template", {name: `Table ${RUN}`, is_storable: true});
    const bom = await admin.create("mrp.bom", {
        product_tmpl_id: product,
        operation_ids: [["Cut", saw], ["Coat", spray]].map(([name, workcenter_id]) =>
            [0, 0, {name, workcenter_id, time_mode: "manual", time_cycle_manual: 240}]),
    });
    const variant = (await admin.get("product.template", product, "product_variant_ids"))[0];
    const order = await admin.create("mrp.production", {product_id: variant, bom_id: bom, product_qty: 1, date_start: at(0, 8)});
    await admin.call("mrp.production", "action_confirm", [[order]]);
    await admin.call("mrp.production", "button_plan", [[order]]);
    const steps = async () =>
        (await admin.call("mrp.workorder", "search_read", [[["production_id", "=", order]], ["date_start", "date_finished"]], {order: "id"}));
    const [cut, coat] = (await steps()).map(({id}) => id);

    await check("E37", "work orders per work center, from Manufacturing > Planning", async () => {
        await u.go("odoo/manufacturing");
        await page.locator(".o_menu_sections button, .o_menu_sections a", {hasText: "Planning"}).first().click();
        await page.locator(".o-dropdown-item, .dropdown-item", {hasText: "Planning by Work Center"}).click();
        await toWeek();
        const before = (await steps()).map((one) => clock(one.date_start));
        await shot("mrp-timeline");
        const got = [await row(`Saw ${RUN}`).locator(".o_pan_gantt_bar").count(), await row(`Paint ${RUN}`).locator(".o_pan_gantt_bar").count()];
        return clean() && same([...got, ...before], [1, 1, "Mon 08:00", "Mon 13:00"]);
    });

    await check("E38", "drags the first work order a day on: Odoo keeps its length, the second one is red and the order starts with it", async () => {
        const [x, y] = await middle(cut);
        const width = (await row(`Saw ${RUN}`).locator(".o_pan_gantt_cells").boundingBox()).width / 7;
        await drag([x, y], [x + width, y]);
        const got = (await steps()).map((one) => clock(one.date_start));
        await shot("mrp-timeline-conflict");
        const start = clock(await admin.get("mrp.production", order, "date_start"));
        const red = await page.locator(`.o_pan_gantt_bar_danger[data-id="${coat}"]`).count();
        return clean() && same([...got, start, red], ["Tue 08:00", "Mon 13:00", "Mon 13:00", 1]);
    });

    await check("E39", "drags the whole order, and its work orders are planned again", async () => {
        await u.go("odoo/manufacturing");
        await page.click(".o_switch_view.o_pan_gantt");
        await toWeek();
        const [x, y] = await middle(order);
        const width = (await row(`Table ${RUN}`).locator(".o_pan_gantt_cells").boundingBox()).width / 7;
        await drag([x, y], [x + width, y]);
        await shot("mrp-timeline-products");
        const got = (await steps()).map((one) => clock(one.date_start));
        // It started on Monday at 13:00, with the second work order.
        return clean() && same(got, ["Tue 13:00", "Wed 08:00"]);
    });

    // ------------------------------------------------------------------------------------------------ time off

    await check("E40", "a colleague sees who is away and not why, an officer sees the type", async () => {
        const shown = [];
        for (const [login, phone] of [[anna, false], [officer, false], [anna, true]]) {
            const a = await open(login, {phone});
            const h = helpers(a);
            await a.go("odoo/time-off-overview");
            if (phone) {
                await a.page.locator(".o_cp_switch_buttons button").first().click();
                await a.still();
                await a.page.locator(".o-dropdown-item, .dropdown-item").nth(1).click();
            } else {
                await a.page.click(".o_switch_view.o_pan_gantt");
            }
            await a.page.waitForSelector(".o_pan_gantt");
            while (await a.page.locator(".o_facet_remove").count()) {
                await a.page.locator(".o_facet_remove").first().click();
                await a.settle(200);
            }
            const month = new Date(`${day(4)}T12:00:00Z`);
            const steps = (month.getUTCFullYear() - new Date().getUTCFullYear()) * 12 + month.getUTCMonth() - new Date().getUTCMonth();
            for (let n = 0; n < steps; n++) {
                await a.page.click(".o_pan_gantt_next");
                await a.settle(300);
            }
            // On a phone the filters stay, and My Team is Anna alone.
            const line = h.row(`${phone ? "Anna" : "Bram"} ${RUN}`).last();
            shown.push((await line.locator(".o_pan_gantt_bar").first().getAttribute("title")).includes("Surgery"));
            await h.shot(`time-off-timeline${phone ? "-phone" : login === officer ? "-officer" : ""}`);
            const said = h.clean();
            if (said !== true) {
                return said;
            }
            await a.close();
        }
        return same(shown, [false, true, false]);
    });

    await quit();
    done();
})().catch((error) => {
    console.error(error);
    process.exit(1);
});
