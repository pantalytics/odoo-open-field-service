// The timeline of all technicians (pan_field_service_timeline). Works in the week after this one.
const L = require("./lib.cjs");
const PLANNING = "action-pan_field_service_timeline.action_planning";
const WHEN = ["scheduled_date_start", "scheduled_date_end", "person_id", "person_ids"];
let admin, s, pia, tess;

// Next Monday, and an hour of a day of that week on the clock of Amsterdam.
const monday = new Date();
monday.setUTCHours(0, 0, 0, 0);
monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7) + 7);
const clock = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Amsterdam", hour: "2-digit", hourCycle: "h23" });
const at = (day, hour) => {
    const guess = new Date(+monday + (day * 24 + hour) * 3600e3);
    return L.utc(new Date(+guess - (+clock.format(guess) - guess.getUTCHours()) * 3600e3));
};
const bar = (id) => `.o_pan_gantt_bar[data-id="${id}"]`;
// Not half a minute for every bar that is not there.
const WAIT = 10000;
const row = (page, name) => page.locator(".o_pan_gantt_row", { has: page.locator(".o_pan_gantt_name", { hasText: name }) }).first();
const shot = async (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/timeline-${name}.png` });
const rest = async (page) => {
    await page.waitForLoadState("networkidle", { timeout: 3000 }).catch(() => {});
    await page.waitForTimeout(400);
};
const scale = async (page, name) => {
    if (await page.locator(`.o_pan_gantt_scale_${name}`).count()) return;
    await page.click(".scale_button_selection");
    await page.click(`.o_scale_button_${name}`);
    await page.waitForSelector(`.o_pan_gantt_scale_${name}`);
};
const week = async (page, path = PLANNING) => {
    await page.open(path);
    await page.waitForSelector(".o_pan_gantt_grid");
    await scale(page, "week");
    await page.click(".o_pan_gantt_next");
    await rest(page);
};
/** Where a moment of a row is on the screen, in columns from the left. */
const spot = async (page, name, column, columns = 7) => {
    const cells = row(page, name).locator(".o_pan_gantt_cells");
    await cells.scrollIntoViewIfNeeded();
    const box = await cells.boundingBox();
    return [box.x + (box.width * column) / columns, box.y + box.height - 3];
};
const drag = async (page, from, to) => {
    await page.mouse.move(...from);
    await page.mouse.down();
    await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, { steps: 4 });
    await page.mouse.move(...to, { steps: 6 });
    await page.mouse.up();
    await rest(page);
};
const middle = async (locator) => {
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox();
    return [box.x + box.width / 2, box.y + box.height / 2];
};
const order = (title, day, hour, vals = {}) =>
    s.order({ pan_title: `${title} ${L.RUN}`, scheduled_date_start: day === null ? false : at(day, hour), scheduled_duration: 2, ...vals });
const plan = async (id) => {
    const r = await s.read(id, WHEN);
    return [r.scheduled_date_start, r.scheduled_date_end, r.person_id && r.person_id[0]].join(" ");
};

L.run([
    ["T01", "Planning opens on the week with a row for everybody, also who has nothing", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        // A week that starts on Monday, whatever the language says.
        const langs = await admin.rpc("res.lang", "search", [[]]);
        await admin.rpc("res.lang", "write", [langs, { week_start: "1" }]);
        pia = await L.login("pia");
        pia.setDefaultTimeout(WAIT);
        await pia.open(PLANNING);
        await pia.waitForSelector(".o_pan_gantt_scale_week");
        const names = await pia.locator(".o_pan_gantt_name").allInnerTexts();
        ok(names[0] === "Unassigned" && names.includes("Tess Technician") && names.includes("Otto Other"), names.join(", "));
    }],
    ["T02", "drag to another day and worker", async (ok) => {
        const id = await order("Boiler", 0, 9);
        await week(pia);
        await drag(pia, await middle(pia.locator(bar(id))), await spot(pia, "Otto Other", 2.25));
        const now = await plan(id);
        ok(now === [at(2, 9), at(2, 11), s.otto].join(" "), now);
    }],
    ["T03", "resize in a day: the other side stays", async (ok) => {
        const id = await order("Pump", 1, 10);
        await pia.open(PLANNING);
        await pia.waitForSelector(".o_pan_gantt_grid");
        await scale(pia, "day");
        for (let i = 0; i < 9 && !(await pia.locator(bar(id)).count()); i++) {
            await pia.click(".o_pan_gantt_next");
            await rest(pia);
        }
        await pia.locator(bar(id)).scrollIntoViewIfNeeded();
        const box = await pia.locator(bar(id)).boundingBox();
        const y = box.y + box.height / 2;
        await drag(pia, [box.x + box.width - 3, y], [box.x + box.width - 3 + box.width / 2, y]);
        const later = await plan(id);
        await drag(pia, [box.x + 7, y], [box.x + 7 + box.width / 2, y]);
        await shot(pia, "day");
        const now = await plan(id);
        ok(later === [at(1, 10), at(1, 13), s.tess].join(" ") && now === [at(1, 11), at(1, 13), s.tess].join(" "), `${later}, then ${now}`);
    }],
    ["T04", "an empty spot makes an order with the worker and the time", async (ok) => {
        await week(pia);
        await pia.mouse.click(...(await spot(pia, "Otto Other", 4.3)));
        await pia.locator(".modal button", { hasText: "New" }).first().click();
        await pia.waitForSelector(".modal div[name=pan_title] input");
        await pia.locator(".modal div[name=pan_title] input").fill(`Made ${L.RUN}`);
        await pia.locator(".modal div[name=pan_customer_id] input").first().fill(`Bakery ${L.RUN}`);
        await pia.locator(".o-autocomplete--dropdown-item", { hasText: `Bakery ${L.RUN}` }).first().click();
        await shot(pia, "new");
        await pia.locator(".modal .o_form_button_save").last().click();
        await pia.waitForSelector(".modal", { state: "detached" });
        await rest(pia);
        const [r] = await admin.rpc("fsm.order", "search_read", [[["pan_title", "=", `Made ${L.RUN}`]], [...WHEN, "scheduled_duration"]]);
        ok(r?.person_id[0] === s.otto && r.scheduled_date_start === at(4, 8) && r.scheduled_date_end === at(4, 17) && (await pia.locator(bar(r.id)).count()) === 1, JSON.stringify(r));
    }],
    ["T05", "an unplanned order on an empty spot keeps its length", async (ok) => {
        const id = await order("Loose", null, 0, { person_id: false, scheduled_duration: 3 });
        await week(pia);
        await pia.mouse.click(...(await spot(pia, "Tess Technician", 3.3)));
        await pia.waitForSelector(".modal .o_data_row, .modal .o_kanban_record");
        await shot(pia, "choose");
        await pia.locator(".modal .o_data_row", { hasText: `Loose ${L.RUN}` }).first().locator("td").nth(1).click();
        await pia.waitForSelector(".modal", { state: "detached" });
        await rest(pia);
        const now = await plan(id);
        ok(now === [at(3, 8), at(3, 11), s.tess].join(" "), now);
    }],
    ["T06", "double booked: said after the drag, and marked on both", async (ok) => {
        const first = await order("First", 0, 13), second = await order("Second", 1, 13, { person_id: s.otto });
        await week(pia);
        await drag(pia, await middle(pia.locator(bar(second))), await spot(pia, "Tess Technician", 0.75));
        const said = await pia.locator(".o_notification").allInnerTexts();
        await shot(pia, "double-booked");
        const marks = await pia.locator(`${bar(first)} .o_pan_gantt_mark, ${bar(second)} .o_pan_gantt_mark`).count();
        ok(/Tess Technician is also planned on/.test(said.join()) && marks === 2, `${marks} ${said.join(" ")}`);
    }],
    ["T07", "a holiday refuses, says which day, and the bar goes back", async (ok) => {
        const [company] = await admin.rpc("res.company", "search", [[]], { limit: 1 });
        const [allowed] = await admin.rpc("res.company", "read", [[company], ["fsm_order_allow_schedule_on_leave"]]);
        await admin.rpc("res.company", "write", [[company], { fsm_order_allow_schedule_on_leave: false }]);
        const [leave] = await admin.rpc("resource.calendar.leaves", "create", [[{ name: "Winter closing", date_from: at(4, 0), date_to: at(4, 23), company_id: company }]]);
        try {
            const id = await order("Valve", 2, 9);
            const before = await plan(id);
            await week(pia);
            await drag(pia, await middle(pia.locator(bar(id))), await spot(pia, "Tess Technician", 4.25));
            const text = await pia.locator(".modal-body").innerText();
            await shot(pia, "holiday");
            await pia.locator(".modal-footer button").first().click();
            ok(/Winter closing/.test(text) && (await plan(id)) === before, text);
        } finally {
            await admin.rpc("resource.calendar.leaves", "unlink", [[leave]]);
            await admin.rpc("res.company", "write", [[company], { fsm_order_allow_schedule_on_leave: allowed.fsm_order_allow_schedule_on_leave }]);
        }
    }],
    ["T08", "a started order shows as running and does not move", async (ok) => {
        const id = await order("Running", 2, 14);
        tess = await L.login("tess");
        tess.setDefaultTimeout(WAIT);
        await tess.rpc("fsm.order", "pan_action_start", [[id]]);
        try {
            const before = await plan(id);
            await week(pia);
            const running = await pia.locator(`${bar(id)}.o_pan_fsm_running`).count();
            await drag(pia, await middle(pia.locator(bar(id))), await spot(pia, "Otto Other", 3.25));
            ok(running === 1 && (await plan(id)) === before, await plan(id));
        } finally {
            await tess.rpc("fsm.order", "pan_action_stop", [[id]]);
        }
    }],
    ["T09", "a colleague was first: refused, and the screen is up to date", async (ok) => {
        const id = await order("Shared", 0, 15);
        await week(pia);
        await admin.rpc("fsm.order", "write", [[id], { person_id: s.otto }]);
        await drag(pia, await middle(pia.locator(bar(id))), await spot(pia, "Tess Technician", 3.75));
        const text = await pia.locator(".modal-body").innerText();
        await pia.locator(".modal-footer button").first().click();
        const there = await row(pia, "Otto Other").locator(bar(id)).count();
        ok(/Somebody changed this/.test(text) && there === 1 && (await plan(id)) === [at(0, 15), at(0, 17), s.otto].join(" "), text);
    }],
    ["T10", "a day off is grey, without the reason", async (ok) => {
        const [employee] = await admin.rpc("hr.employee", "search_read", [[["user_id", "=", s.users.otto]], ["resource_id"]]);
        const otto = await L.login("otto");
        const [leave] = await otto.rpc("resource.calendar.leaves", "create", [[{ name: "Surgery", date_from: at(3, 8), date_to: at(3, 17), resource_id: employee.resource_id[0] }]]);
        await week(pia);
        const closed = await row(pia, "Otto Other").locator(".o_pan_gantt_closed_reason").getAttribute("title");
        const amount = await row(pia, "Otto Other").locator(".o_pan_gantt_amount").innerText();
        await shot(pia, "week");
        const text = await pia.content();
        await otto.rpc("resource.calendar.leaves", "unlink", [[leave]]);
        ok(closed === "Time Off" && !text.includes("Surgery") && /\/ 32/.test(amount), `${closed} ${amount}`);
    }],
    ["T11", "two workers and several days: on both rows, and one of them changes", async (ok) => {
        const [kim] = await admin.rpc("fsm.person", "create", [[{ name: `Kim ${L.RUN}` }]]);
        const id = await order("Roof", 0, 8, { person_ids: [[6, 0, [s.otto]]], scheduled_duration: 57 });
        await week(pia);
        const rows = await pia.locator(bar(id)).count();
        await drag(pia, await middle(row(pia, "Otto Other").locator(bar(id))), await spot(pia, `Kim ${L.RUN}`, 1.5));
        const r = await s.read(id, WHEN);
        await shot(pia, "several");
        ok(rows === 2 && r.person_id[0] === s.tess && String(r.person_ids) === String(kim) && r.scheduled_date_start === at(0, 8), `${rows} ${JSON.stringify(r)}`);
    }],
    ["T12", "after the calendar in All Orders, and a bar tells about its order", async (ok) => {
        const id = await order("Details", 2, 16);
        await pia.open("action-fieldservice.action_fsm_operation_order");
        const views = await pia.locator(".o_switch_view").evaluateAll((all) => all.map((one) => one.className.match(/o_(list|calendar|pan_gantt|pan_map|kanban)\b/)?.[1]));
        await pia.click(".o_switch_view.o_pan_gantt");
        await pia.waitForSelector(".o_pan_gantt_grid");
        await scale(pia, "month");
        for (let i = 0; i < 2 && !(await pia.locator(bar(id)).count()); i++) {
            await pia.click(".o_pan_gantt_next");
            await rest(pia);
        }
        await pia.locator(bar(id)).scrollIntoViewIfNeeded();
        await pia.locator(bar(id)).click();
        const text = await pia.locator(".o_pan_gantt_popover").innerText();
        await shot(pia, "month");
        await pia.click(".o_pan_gantt_open");
        await pia.waitForSelector(".modal div[name=pan_title] input");
        ok(views.join() === "list,calendar,pan_gantt,pan_map" && /Keizersgracht 1/.test(text) && /\+31 20 123 4567/.test(text) && /Tess Technician/.test(text), `${views} ${text.replace(/\n/g, " ")}`);
        await pia.keyboard.press("Escape");
    }],
    ["T13", "a technician looks at their own week and moves nothing", async (ok) => {
        const own = await order("Own", 3, 13), other = await order("Not theirs", 3, 13, { person_id: s.otto });
        await tess.open("action-pan_field_service.action_my_work_window");
        await tess.click(".o_switch_view.o_pan_gantt");
        await tess.waitForSelector(".o_pan_gantt_grid");
        await tess.click(".o_pan_gantt_next");
        await rest(tess);
        const before = await plan(own);
        const names = await tess.locator(".o_pan_gantt_name").allInnerTexts();
        await drag(tess, await middle(tess.locator(bar(own))), await spot(tess, "Tess Technician", 1.25));
        const refused = await tess.rpc("fsm.order", "pan_gantt_write", [[own], { scheduled_date_start: at(4, 9), scheduled_date_end: at(4, 10) }, {}]).then(() => "", (e) => e.message);
        await tess.keyboard.press("Escape");
        await tess.locator(bar(own)).dblclick();
        await tess.waitForSelector(".modal button[name=pan_action_start]");
        await shot(tess, "technician");
        ok(!names.includes("Unassigned") && !(await tess.locator(bar(other)).count()) && !(await tess.locator(".o_pan_gantt_new").count()) && /Only a planner/.test(refused) && (await plan(own)) === before, `${names} ${refused}`);
    }],
    ["T14", "on a phone Planning opens on the day, in a screen that does not scroll sideways", async (ok) => {
        const phone = await L.login("pia", { phone: true });
        const noon = `${L.utc(new Date()).slice(0, 10)} 11:00:00`;
        const id = await s.order({ pan_title: `Today ${L.RUN}`, scheduled_date_start: noon, scheduled_duration: 2 });
        await phone.open(PLANNING);
        await phone.waitForSelector(".o_pan_gantt_scale_day");
        // The first sign-in opens a chat over everything.
        await phone.locator(".o-mail-ChatWindow button[title*=Close]").first().click({ timeout: 4000 }).catch(() => {});
        await rest(phone);
        await shot(phone, "phone-day");
        await phone.locator(bar(id)).first().evaluate((el) => el.scrollIntoView({ block: "center", inline: "center" }));
        await phone.locator(bar(id)).first().tap();
        await phone.waitForSelector(".o_pan_gantt_popover");
        await shot(phone, "phone-details");
        const wide = await phone.evaluate(() => document.documentElement.scrollWidth);
        ok(wide <= 390, `${wide} wide`);
        await phone.keyboard.press("Escape");
        await scale(phone, "week");
        await shot(phone, "phone-week");
    }],
    ["T15", "nothing went wrong in the browser", async (ok) => {
        const errors = [...pia.errors, ...(tess?.errors || [])];
        ok(!errors.length, errors.join(" | ").slice(0, 300));
    }],
]);
