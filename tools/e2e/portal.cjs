// What the customer sees and hears: the portal, a link to sign, on my way, the appointment.
const { chromium } = require("playwright");
const { U, RUN, login, run, setup, hours } = require("./lib.cjs");

let admin, tess, pia, s, guests;
const shot = (page, name, full = true) =>
    process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/portal-${name}.png`, fullPage: full });

// Without a session, or as a customer.
async function guest({ phone = false, as = null } = {}) {
    guests ||= await chromium.launch();
    const context = await guests.newContext({
        viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
        ...(phone && { hasTouch: true, isMobile: true, deviceScaleFactor: 2 }),
        timezoneId: "Europe/Amsterdam",
    });
    const page = await context.newPage();
    page.errors = [];
    page.on("pageerror", (e) => page.errors.push(String(e)));
    page.on("response", (r) => r.status() >= 500 && page.errors.push(`${r.status()} ${r.url()}`));
    if (as) {
        await page.goto(U + "/web/login");
        await page.fill("#login", as);
        await page.fill("#password", as);
        await page.click("button[type=submit]");
        await page.waitForURL(/\/my/);
    }
    return page;
}
const wide = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const messages = (id) =>
    admin.rpc("mail.message", "search_read", [[["model", "=", "fsm.order"], ["res_id", "=", id]], ["body", "partner_ids"]], { order: "id" });
const link = async (id) => {
    const mails = await admin.rpc("mail.mail", "search_read", [[["model", "=", "fsm.order"], ["res_id", "=", id]], ["body_html"]]);
    const found = mails.map((m) => m.body_html.match(/href="([^"]*\/my\/work_orders\/[^"]*)"/)).filter(Boolean);
    const url = new URL(found.at(-1)[1].replaceAll("&amp;", "&"));
    return U + url.pathname + url.search;
};
const myWork = async (id) => {
    await tess.goto(`${U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
    await tess.waitForSelector(".o_form_view h1");
};
const draw = async (page) => {
    const pad = page.locator("canvas.o_web_sign_signature, .o_web_sign_signature canvas").first();
    await pad.waitFor();
    await pad.scrollIntoViewIfNeeded();
    const b = await pad.boundingBox();
    await page.mouse.move(b.x + 30, b.y + 30);
    await page.mouse.down();
    await page.mouse.move(b.x + 120, b.y + b.height - 30, { steps: 8 });
    await page.mouse.move(b.x + 200, b.y + 30, { steps: 8 });
    await page.mouse.up();
};

run([
    ["C0", "sign in and make data", async (ok) => {
        admin = await login("admin");
        s = await setup(admin);
        await admin.rpc("res.lang", "action_unarchive", [await admin.rpc("res.lang", "search", [[["code", "=", "nl_NL"], ["active", "=", false]]])]);
        const [portal] = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "base"], ["name", "=", "group_portal"]], ["res_id"]]);
        s.portal = async (name, lang, partner) => (await admin.rpc("res.users", "create", [[{
            login: name, name, password: name, email: `${name}@example.com`, tz: "Europe/Amsterdam", lang,
            group_ids: [[6, 0, [portal.res_id]]], ...partner,
        }]]))[0];
        // Before anybody else: the technician and the office write in English to a Dutch customer.
        await admin.rpc("res.partner", "write", [[s.customer], { lang: "nl_NL" }]);
        s.dutch = `anna${RUN}`;
        s.english = `ben${RUN}`;
        await s.portal(s.dutch, "nl_NL", { parent_id: s.customer });
        await s.portal(s.english, "en_US", { parent_id: s.customer });
        await s.portal(`zoe${RUN}`, "en_US", {});
        tess = await login("tess", { phone: true });
        pia = await login("pia");
        ok(true);
    }],
    ["C1", "the customer looks up their work orders", async (ok) => {
        const id = await s.order({ description: "<p>It leaks near the pump</p>", todo: "<p>SECRET note</p>" });
        for (let n = 1; n < 4; n++) await s.order({ pan_title: `Visit ${n}`, scheduled_date_start: hours(24 * n) });
        const { name } = await s.read(id, ["name"]);
        const said = [];
        for (const [as, phone] of [[s.english, false], [s.dutch, true]]) {
            const page = await guest({ as, phone });
            const card = page.locator("a[href*='/my/work_orders']").first();
            await card.waitFor();
            await shot(page, `home-${phone ? 390 : 1440}`);
            await card.click();
            await page.waitForSelector(`text=${name}`);
            await shot(page, `list-${phone ? 390 : 1440}`);
            const over = await wide(page);
            await page.click(`a:has-text("${name}")`);
            await page.waitForSelector("text=It leaks near the pump");
            await shot(page, `planned-${phone ? 390 : 1440}`);
            const text = await page.innerText("#wrap");
            said.push(over <= 0 && (await wide(page)) <= 0 && !/SECRET/.test(text) && text.includes(phone ? "Wanneer" : "When") && !page.errors.length);
            await page.context().close();
        }
        ok(said.every(Boolean), JSON.stringify(said));
    }],
    ["C2", "nobody home: the customer is asked and signs on their phone", async (ok) => {
        const id = await s.order({ resolution: "<p>Replaced the valve</p>", pan_photo_ids: [[0, 0, { image_1920: require("./lib.cjs").PNG.toString("base64") }]] });
        await myWork(id);
        await shot(tess, "phone-form");
        await tess.locator("button[name=pan_action_finish_unsigned]:visible").click();
        await tess.locator("[name=ask_customer] input").waitFor();
        await tess.locator("[name=ask_customer] input").check();
        await tess.waitForSelector("text=bakery@example.com");
        await shot(tess, "finish-ask", false);
        await tess.locator(".modal-footer button.btn-primary:visible, footer button.btn-primary:visible").first().click();
        await tess.waitForSelector("[name=ask_customer]", { state: "detached" });
        const url = await link(id);
        const page = await guest({ phone: true });
        await page.goto(url);
        await page.waitForSelector("text=Replaced the valve");
        await shot(page, "to-sign-390");
        const dutch = /Tekenen/.test(await page.innerText("#wrap"));
        await page.waitForSelector("text=Volledige naam");
        await page.fill("#sign input[type=text]", "Bert Bakker");
        await draw(page);
        await shot(page, "drawn-390", false);
        await page.click("#sign button.o_portal_sign_submit");
        await page.waitForSelector("text=Je handtekening is opgeslagen");
        await shot(page, "signed-390");
        const o = await s.read(id, ["signed_by", "signed_on", "signature", "pan_signed"]);
        const again = await guest();
        await again.goto(url);
        await shot(again, "signed-1440");
        ok(dutch && o.signed_by === "Bert Bakker" && o.signed_on && o.signature && !(await again.locator("#sign").count()) && !page.errors.length && !tess.errors.length,
            JSON.stringify([dutch, o.signed_by, page.errors, tess.errors]));
    }],
    ["C3", "the report changes while the customer reads it", async (ok) => {
        const id = await s.order({ resolution: "<p>Replaced the valve</p>" });
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        await pia.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        await pia.click("button[name=pan_action_ask_signature]");
        await pia.waitForSelector(".o_notification");
        await shot(pia, "office", false);
        const page = await guest();
        await page.goto(await link(id));
        await page.waitForSelector("#sign");
        await shot(page, "to-sign-1440");
        await admin.rpc("fsm.order", "write", [[id], { resolution: "<p>Replaced the pump</p>" }]);
        await page.fill("#sign input[type=text]", "Bert Bakker");
        await draw(page);
        await page.click("#sign button.o_portal_sign_submit");
        await page.waitForSelector(".alert-warning");
        await shot(page, "changed-1440");
        const before = (await s.read(id, ["signed_on"])).signed_on;
        const text = await page.innerText("#wrap");
        await page.fill("#sign input[type=text]", "Bert Bakker");
        await draw(page);
        await page.click("#sign button.o_portal_sign_submit");
        await page.waitForSelector(".alert-success");
        ok(!before && /pump/.test(text) && (await s.read(id, ["signed_on"])).signed_on, text.slice(0, 80));
    }],
    ["C4", "a link that ended", async (ok) => {
        const id = await s.order();
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        await admin.rpc("fsm.order", "pan_action_ask_signature", [[id]]);
        const url = await link(id);
        await admin.rpc("fsm.order", "action_cancel", [[id]]);
        const page = await guest({ phone: true });
        const answer = await page.goto(url);
        await shot(page, "gone-390");
        ok(answer.status() === 404 && !(await page.locator("#sign").count()));
    }],
    ["C5", "the technician is on the way", async (ok) => {
        const id = await s.order();
        await myWork(id);
        await tess.click("button[name=pan_action_on_my_way]");
        await tess.waitForSelector("[name=minutes] input");
        await shot(tess, "on-my-way", false);
        await tess.fill("[name=minutes] input", "15");
        await tess.locator(".modal button[name=action_confirm]:visible").evaluate((b) => { b.click(); b.click(); });
        await tess.waitForSelector("[name=minutes]", { state: "detached" });
        await tess.waitForTimeout(500);
        await shot(tess, "on-my-way-sent", false);
        const told = (await messages(id)).filter((m) => m.partner_ids.includes(s.customer));
        ok(told.length === 1 && /onderweg/.test(told[0].body) && !tess.errors.length, JSON.stringify([told.map((m) => m.body), tess.errors]));
    }],
    ["C6", "the office sends the appointment, moves it and cancels it", async (ok) => {
        const id = await s.order({ scheduled_date_start: hours(48) });
        const said = [];
        for (const change of [{}, { scheduled_date_start: hours(72) }, null]) {
            if (change === null) await admin.rpc("fsm.order", "action_cancel", [[id]]);
            else if (change.scheduled_date_start) await admin.rpc("fsm.order", "write", [[id], change]);
            await pia.open(`action-fieldservice.action_fsm_operation_order/${id}`);
            await pia.locator("button[name=pan_action_send_appointment]:visible").first().click();
            await pia.waitForSelector(".o_notification");
            await shot(pia, `appointment-${said.length}`, false);
            await pia.waitForTimeout(500);
            said.push((await messages(id)).filter((m) => m.partner_ids.includes(s.customer)).at(-1)?.body);
        }
        await pia.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        const left = await pia.locator("button[name=pan_action_send_appointment]:visible").count();
        ok(/afspraak is op/.test(said[0]) && /verzet/.test(said[1]) && /gaat niet door/.test(said[2]) && !left, JSON.stringify(said));
    }],
    ["C7", "the setting", async (ok) => {
        await admin.open("settings#fieldservice");
        const block = admin.locator("[name=pan_mail_appointment]");
        await admin.locator(".settings_tab .tab[data-key=fieldservice]").click();
        await block.scrollIntoViewIfNeeded();
        await shot(admin, "setting", false);
        ok(!(await block.locator("input").isChecked()));
        await guests.close();
    }],
]);
