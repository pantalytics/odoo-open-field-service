// Visits that come back: the planner sets it up, changes one or all, and stops it.
const L = require("./lib.cjs");
let admin, s, pia, first, series;
const ORDERS = "action-fieldservice.action_fsm_operation_order";
const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 300)))
        if (await fn()) return true;
    return false;
};
const shot = async (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/repeat-${name}.png`, fullPage: false });
const pick = async (page, field, text) => {
    await page.locator(`div[name=${field}] input`).first().fill(text);
    await page.locator(".o-autocomplete--dropdown-item", { hasText: text }).first().click();
};
const choose = async (page, field, text) => {
    const box = page.locator(`div[name=${field}] select, div[name=${field}] input`).first();
    if ((await box.evaluate((el) => el.tagName)) === "SELECT") return box.selectOption({ label: text });
    await box.click();
    await page.locator(".o_select_menu_item", { hasText: text }).first().click();
};
const save = async (page) => {
    await page.click(".o_form_button_save");
    await page.waitForSelector(".o_form_button_save", { state: "hidden" });
};
const visits = () => admin.rpc("fsm.order", "search_read", [[["pan_repeat_id", "=", series]], ["name", "pan_title", "scheduled_date_start", "pan_repeat_date", "stage_id", "person_id"]], { order: "scheduled_date_start" });
const open = async () => (await visits()).filter((v) => !/Cancel/.test(v.stage_id[1]));

L.run([
    ["R01", "Recurring on a new order: the next visits show, and are there after saving", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        pia = await L.login("pia");
        await pia.open(`${ORDERS}/new`);
        await pia.locator("div[name=pan_title] input").fill(`Yearly check ${L.RUN}`);
        await pick(pia, "pan_customer_id", `Bakery ${L.RUN}`);
        await pick(pia, "person_id", "Tess Technician");
        await pia.locator("div[name=pan_recurring] input").click();
        await pia.locator("div[name=scheduled_date_start] input, div[name=scheduled_date_start] button").first().click();
        await pia.keyboard.press("Escape");
        await pia.locator("div[name=scheduled_date_start] input").fill("01/31/2030 09:00:00 AM");
        await pia.keyboard.press("Tab");
        const next = pia.locator("div[name=pan_repeat_next]");
        await until(async () => (await next.count()) && (await next.innerText()).includes("2030"));
        await pia.locator("div[name=pan_recurring]").scrollIntoViewIfNeeded();
        await shot(pia, "1-new");
        const text = await next.innerText();
        ok(/02\/28\/2030.*03\/31\/2030.*04\/30\/2030/.test(text), text);
        await pia.locator("div[name=pan_repeat_interval] input").fill("2");
        await choose(pia, "pan_repeat_unit", "Weeks");
        await pia.waitForSelector("div[name=pan_mon] input");
        ok(await pia.locator("div[name=pan_thu] input").isChecked(), "the day it is on now, a Thursday");
        await shot(pia, "2-weeks");
        await pia.click(".o_form_button_cancel");
    }],
    ["R02", "every week from tomorrow: the visits are there, with a button to them", async (ok) => {
        first = await s.order({ pan_title: `Round ${L.RUN}`, scheduled_date_start: L.hours(24), scheduled_duration: 1 });
        await pia.open(`${ORDERS}/${first}`);
        await pia.locator("div[name=pan_recurring] input").click();
        await choose(pia, "pan_repeat_unit", "Weeks");
        await save(pia);
        series = (await s.read(first, ["pan_repeat_id"])).pan_repeat_id[0];
        const all = await visits();
        ok(all.length >= 12 && all.length <= 14 && all.every((v) => v.stage_id[1] === "Scheduled"), `${all.length} visits`);
        const told = await admin.rpc("mail.message", "search_count", [[["model", "=", "fsm.order"], ["body", "ilike", `Round ${L.RUN}`], ["message_type", "=", "user_notification"]]]);
        ok(told === 1, `${told} message`);
        await shot(pia, "3-saved");
        await pia.click("button[name=pan_action_open_series]");
        await pia.waitForSelector("div[name=order_ids] .o_data_row");
        await shot(pia, "4-series");
        ok((await pia.locator(".o_form_view").innerText()).includes("Every week"));
    }],
    ["R03", "one visit moved: the others stay", async (ok) => {
        const [, second] = await visits();
        await pia.open(`${ORDERS}/${second.id}`);
        await pia.locator("div[name=pan_title] input").fill(`Only this ${L.RUN}`);
        await save(pia);
        const all = await visits();
        ok(all.filter((v) => v.pan_title.startsWith("Only this")).length === 1);
    }],
    ["R04", "this and the later ones: another worker and subject, the earlier stay", async (ok) => {
        const [, , third] = await visits();
        await pia.open(`${ORDERS}/${third.id}`);
        await pia.locator("div[name=pan_title] input").fill(`Later ${L.RUN}`);
        await pick(pia, "person_id", "Otto Other");
        await pia.locator("div[name=pan_repeat_update] .o_radio_item", { hasText: "later" }).locator("input").click();
        await shot(pia, "5-later");
        await save(pia);
        const all = await visits();
        const changed = all.filter((v) => v.pan_title === `Later ${L.RUN}` && v.person_id[1] === "Otto Other");
        ok(changed.length === all.length - 2, `${changed.length} of ${all.length}`);
    }],
    ["R05", "another rhythm on the first: fewer visits, none twice", async (ok) => {
        await pia.open(`${ORDERS}/${first}`);
        await choose(pia, "pan_repeat_unit", "Months");
        await save(pia);
        const left = await open();
        const days = left.map((v) => v.pan_repeat_date);
        ok(left.length <= 4 && left.length >= 3 && new Set(days).size === days.length, days.join(" "));
    }],
    ["R06", "Cancel Order asks: this visit, or the later ones too", async (ok) => {
        const [, second] = await open();
        await pia.open(`${ORDERS}/${second.id}`);
        await pia.click("button[name=pan_action_cancel_visits]");
        await pia.waitForSelector(".modal div[name=visits]");
        await shot(pia, "6-cancel");
        await pia.locator(".modal .o_radio_item", { hasText: "later" }).locator("input").click();
        await pia.locator(".modal button[name=action_confirm]").dblclick();
        await pia.waitForSelector(".modal", { state: "hidden" });
        const left = await open();
        const [r] = await admin.rpc("pan.fsm.repeat", "search_read", [[["id", "=", series], ["active", "in", [true, false]]], ["active"]]);
        ok(left.length === 1 && left[0].id === first && !r.active, `${left.length} left`);
    }],
    ["R07", "the list of recurring visits, and Stop", async (ok) => {
        const id = await s.order({ pan_title: `Listed ${L.RUN}`, scheduled_date_start: L.hours(48) });
        await pia.rpc("fsm.order", "write", [[id], { pan_recurring: true, pan_repeat_interval: 1, pan_repeat_unit: "month", pan_repeat_type: "forever" }]);
        await pia.open("action-pan_field_service.action_pan_fsm_repeat");
        await shot(pia, "7-list");
        const row = pia.locator(".o_data_row", { hasText: `Listed ${L.RUN}` });
        ok(/Every month/.test(await row.innerText()), await row.innerText());
        await row.locator("td[name=title]").click();
        await pia.click("button[name=pan_action_stop]");
        await pia.waitForSelector(".modal div[name=planned]");
        await shot(pia, "8-stop");
        await pia.locator(".modal button[name=action_confirm]").click();
        await pia.waitForSelector(".modal", { state: "hidden" });
        await pia.waitForSelector(".ribbon");
        ok(!(await pia.locator("button[name=pan_action_stop]").count()), "stopped");
    }],
    ["R08", "on 390 px nothing sticks out", async (ok) => {
        const id = await s.order({ pan_title: `Narrow ${L.RUN}`, scheduled_date_start: L.hours(72) });
        await pia.setViewportSize({ width: 390, height: 844 });
        await pia.open(`${ORDERS}/${id}`);
        await pia.locator("div[name=pan_recurring] input").click();
        await choose(pia, "pan_repeat_unit", "Weeks");
        await pia.locator("div[name=pan_recurring]").scrollIntoViewIfNeeded();
        await shot(pia, "9-narrow");
        const wide = await pia.evaluate(() => [...document.querySelectorAll("[name=schedule] *, #schedule *, .o_form_sheet .o_inner_group *")].filter((el) => el.getBoundingClientRect().right > 391 && el.offsetParent && !el.closest(".o_field_x2many")).length);
        ok(wide === 0, `${wide} elements`);
        await pia.click(".o_form_button_cancel");
    }],
    ["R09", "no script errors on the way", async (ok) => ok(!pia.errors.length && !admin.errors.length, [...pia.errors, ...admin.errors].join(" "))],
]);
