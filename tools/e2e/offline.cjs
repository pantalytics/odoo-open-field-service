// A job without a network, on the page of pan_field_service_offline. The browser is really
// closed and opened again, and setOffline cuts the page and the service worker off.
const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require("playwright");
const L = require("./lib.cjs");
const { w, setup, until, shot } = require("./worksheet_lib.cjs");

const PAGE = `${L.U}/field-service/today`;
const open = [];

// A phone with a disk: what is on it stays when the browser closes.
class Phone {
    static async of(login, options = {}) {
        const phone = new Phone();
        phone.dir = fs.mkdtempSync(path.join(os.tmpdir(), "pan-phone-"));
        phone.options = options;
        await phone.boot();
        if (login) await phone.login(login);
        return phone;
    }
    async boot({ offline = false } = {}) {
        this.context = await chromium.launchPersistentContext(this.dir, {
            viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2,
            timezoneId: "Europe/Amsterdam", ...this.options,
        });
        await this.context.setOffline(offline);
        this.errors = [];
        // OWL says what went wrong in the cause.
        await this.context.addInitScript(() =>
            addEventListener("unhandledrejection", ({ reason }) => {
                while (reason?.cause) reason = reason.cause;
                console.error("Uncaught", reason?.stack || reason);
            })
        );
        this.page = this.context.pages()[0] || (await this.context.newPage());
        this.watch(this.page);
        open.push(this);
    }
    watch(page) {
        page.on("console", (m) => m.text().startsWith("Uncaught ") && this.errors.unshift(m.text()));
        page.on("pageerror", (e) => this.errors.push(String(e.stack || e)));
    }
    async login(login) {
        await this.page.goto(`${L.U}/web/login?redirect=/field-service/today`);
        await this.page.fill("#login", login);
        await this.page.fill("#password", login);
        await this.page.click("button[type=submit]");
        await this.page.waitForURL(/field-service\/today/);
        await this.ready();
    }
    // The work is on the phone, and the page too.
    async ready() {
        await this.page.waitForSelector(".o_pan_refreshed");
        await this.page.evaluate(() => navigator.serviceWorker.ready);
        await until(() => this.page.evaluate(() => navigator.serviceWorker.controller !== null));
    }
    async offline(is = true) {
        await this.context.setOffline(is);
    }
    async restart({ offline = true } = {}) {
        await this.context.close();
        await this.boot({ offline });
        await this.page.goto(PAGE);
        await this.page.waitForSelector(".o_pan_state");
    }
    async order(id) {
        await this.page.goto(`${PAGE}#${id}`);
        await this.page.waitForSelector(".o_pan_finish, .o_pan_refused, .o_pan_hours");
    }
    tap(selector) {
        return this.page.locator(selector).first().tap();
    }
    question(name) {
        return this.page.locator(".o_pan_answer", { hasText: name });
    }
    async sign(name, inside = this.page) {
        await inside.locator(".o_pan_signer").fill(name);
        const box = await inside.locator("canvas").boundingBox();
        const { mouse } = this.page;
        await mouse.move(box.x + 60, box.y + 120);
        await mouse.down();
        for (let i = 0; i < 12; i++) await mouse.move(box.x + 60 + i * 18, box.y + 120 + (i % 2) * 60);
        await mouse.up();
        await this.tap(".o_pan_save_signature");
        await this.page.waitForSelector(".o_pan_pad", { state: "detached" });
    }
    waiting() {
        return this.page.evaluate(
            () =>
                new Promise((resolve, reject) => {
                    const ask = indexedDB.open("pan_field_service_offline");
                    ask.onerror = () => reject(ask.error);
                    ask.onsuccess = () => {
                        const all = ask.result.transaction("queue").objectStore("queue").getAll();
                        all.onsuccess = () => {
                            ask.result.close();
                            resolve(all.result);
                        };
                    };
                })
        );
    }
    sent(ms = 30000) {
        return until(async () => !(await this.waiting()).length, ms);
    }
    // The page notices by itself; a new page does as well.
    async online() {
        await this.offline(false);
    }
    async close() {
        await this.context.close().catch(() => {});
        fs.rmSync(this.dir, { recursive: true, force: true });
    }
}

const fields = [
    "is_closed", "pan_duration", "signed_by", "signature", "resolution", "pan_material_ids",
    "pan_photo_ids", "pan_clock_ids", "stage_id", "date_start", "date_end",
];
const read = async (id) => (await w.admin.rpc("fsm.order", "read", [[id], fields]))[0];
const job = async (vals = {}) => {
    const id = await w.s.order({ pan_title: "Boiler maintenance", ...vals });
    await w.admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: w.template }]]);
    return id;
};
const stop = (id) => w.tess.rpc("fsm.order", "pan_action_stop", [[id]]);
const picture = { name: "p.png", mimeType: "image/png", buffer: L.PNG };
const scenarios = [];
const add = (id, what, fn) =>
    scenarios.push([id, what, async (ok) => {
        try {
            await fn(ok);
            for (const phone of open) ok(!phone.errors.length, phone.errors.join(" | ").slice(0, 300) || "no errors");
        } catch (e) {
            for (const phone of open) ok(!phone.errors.length, phone.errors.join(" | ").slice(0, 600) || "no errors");
            for (const [i, phone] of open.entries()) await shot(phone.page, `failed-${id}-phone-${i}`).catch(() => {});
            throw e;
        } finally {
            for (const phone of open.splice(0)) await phone.close();
        }
    }]);

add("O390", "a whole job without a network, from a cold start", async (ok) => {
    await setup();
    for (const { order_id } of await w.admin.rpc("pan.fsm.clock", "search_read", [[], ["order_id"]])) await stop(order_id[0]);
    await w.admin.rpc("product.product", "create", [[{ name: "Circulation pump", list_price: 5 }]]);
    const id = await job({ description: "<p>Water under the boiler</p>" });
    const phone = await Phone.of("tess");
    const { page } = phone;
    ok(await page.locator(`[data-id="${id}"]`).count(), "the order is on the phone");
    await shot(page, "off-list");
    await phone.offline();
    await phone.restart();
    ok(await phone.page.locator(".o_pan_not_connected").count(), "it says there is no connection");
    await shot(phone.page, "off-list-cold");
    await phone.page.locator(`[data-id="${id}"]`).tap();
    await phone.page.waitForSelector(".o_pan_start");
    ok(await phone.page.getByText("Water under the boiler").count(), "the request");
    ok((await phone.page.locator(".o_pan_phone").getAttribute("href")).startsWith("tel:+31"), "the phone number");
    ok(await phone.page.locator(".o_pan_route").count(), "the route");
    await shot(phone.page, "off-order", { fullPage: true });
    await phone.tap(".o_pan_start");
    await phone.page.waitForSelector(".o_pan_stop");
    await phone.question("Valve closed").locator(".o_pan_yes").tap();
    await phone.question("Serial number").locator("input").fill("SN 12");
    await phone.question("Pressure").locator("input").fill("2,1");
    await phone.question("Condition").getByText("Worn").tap();
    await phone.question("Next visit").locator("input").fill("2027-12-10");
    await phone.question("Photo of the burner").locator("input[type=file]").setInputFiles(picture);
    await phone.question("Remarks").locator("textarea").fill("Old but fine");
    await phone.question("Tenant").getByText("Sign").tap();
    await phone.sign("Tom Tenant");
    await phone.page.locator("#notes").fill("New pump\nBled the radiators");
    await phone.tap(".o_pan_add_material");
    await phone.page.locator(".o_pan_search").fill("circ pump");
    await phone.page.locator(".o_pan_products button").first().tap();
    await phone.tap(".o_pan_materials [aria-label=More]");
    await phone.page.locator(".o_pan_take_photo").setInputFiles(picture);
    await phone.page.waitForSelector(".o_pan_thumb");
    await shot(phone.page, "off-order-filled", { fullPage: true });
    // The phone runs empty in the middle of it.
    await phone.restart();
    await phone.order(id);
    ok((await phone.page.locator("#notes").inputValue()) === "New pump\nBled the radiators", "typed text is still there");
    ok(await phone.page.locator(".o_pan_stop").count(), "the clock still runs");
    await phone.tap(".o_pan_sign");
    await phone.page.waitForSelector(".o_pan_pad");
    await shot(phone.page, "off-sign");
    await phone.sign("Ada Customer");
    await shot(phone.page, "off-signed", { fullPage: true });
    await phone.tap(".o_pan_finish");
    await phone.page.waitForSelector(".o_pan_card");
    await shot(phone.page, "off-list-to-send");
    const before = await read(id);
    ok(!before.is_closed && !before.resolution, "nothing reached the server");
    await phone.online();
    ok(await phone.sent(), "all of it was sent without a hand");
    const after = await read(id);
    ok(after.is_closed && after.signed_by === "Ada Customer" && after.signature, "signed and done");
    ok(/New pump/.test(after.resolution), "what was done");
    ok(after.pan_material_ids.length === 1 && after.pan_photo_ids.length === 1 && !after.pan_clock_ids.length, "one of each");
    const [line] = await w.admin.rpc("pan.fsm.material", "read", [after.pan_material_ids, ["quantity", "product_id"]]);
    ok(line.quantity === 2 && /Circulation/.test(line.product_id[1]), "two pumps");
    const rows = await w.admin.rpc("pan.fsm.worksheet.answer", "search_read", [[["order_id", "=", id]], ["name", "answer"]]);
    const said = Object.fromEntries(rows.map((r) => [r.name, r.answer]));
    ok(said["Valve closed"] === "Yes" && /2.1/.test(said.Pressure) && said.Condition === "Worn" && said.Remarks === "Old but fine", JSON.stringify(said));
    await until(async () => !(await phone.page.locator(`[data-id="${id}"]`).count()));
    ok(!(await phone.page.locator(`[data-id="${id}"]`).count()), "and it is off the phone");
    const left = await phone.page.evaluate(() => new Promise((resolve) => {
        const ask = indexedDB.open("pan_field_service_offline");
        ask.onsuccess = () => {
            const files = ask.result.transaction("files").objectStore("files").count();
            files.onsuccess = () => (ask.result.close(), resolve(files.result));
        };
    }));
    ok(left === 0, "no photo is left on the phone");
});

add("O391", "the answer gets lost half way: exactly once", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.tap(".o_pan_start");
    await phone.page.waitForSelector(".o_pan_stop");
    await phone.page.locator(".o_pan_take_photo").setInputFiles(picture);
    await phone.page.waitForSelector(".o_pan_thumb");
    await phone.tap(".o_pan_stop");
    await phone.page.waitForSelector(".o_pan_start");
    let lost = 0;
    const seen = new Set();
    // The server does it, the phone never hears of it.
    await phone.context.route("**/field-service/action", async (route) => {
        const { key } = route.request().postDataJSON().params.action;
        if (seen.has(key)) return route.continue();
        seen.add(key);
        lost += 1;
        await route.fetch();
        await route.abort("connectionreset");
    });
    await phone.online();
    ok(await until(async () => {
        await phone.page.evaluate(() => window.dispatchEvent(new Event("online")));
        await new Promise((r) => setTimeout(r, 500));
        return !(await phone.waiting()).length;
    }, 60000), "sent in the end");
    ok(lost === 3, `${lost} answers were lost`);
    const after = await read(id);
    ok(after.pan_photo_ids.length === 1 && !after.pan_clock_ids.length, "once each");
});

add("O392", "taken from them meanwhile: they see it, copy it and discard it", async (ok) => {
    const id = await job(), next = await job({ pan_title: "Next job" });
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.page.locator("#notes").fill("Replaced the valve");
    await phone.order(next);
    await phone.page.locator("#notes").fill("Next one is fine");
    await w.admin.rpc("fsm.order", "write", [[id], { person_id: w.s.otto, person_ids: [[6, 0, [w.s.otto]]] }]);
    await phone.online();
    ok(await until(async () => /Next one/.test((await read(next)).resolution || "")), "another order goes on");
    await phone.order(id);
    await phone.page.waitForSelector(".o_pan_refused");
    await shot(phone.page, "off-refused", { fullPage: true });
    ok(await phone.page.getByText("Replaced the valve").count(), "what they wrote is there to read");
    ok(!(await read(id)).resolution, "not on the order");
    await phone.restart({ offline: true });
    await phone.order(id);
    ok(await phone.page.locator(".o_pan_refused").count(), "still there after closing");
    await phone.tap(".o_pan_discard");
    await phone.page.getByText("Cancel").tap();
    ok((await phone.waiting()).length === 1, "not without asking");
    await phone.tap(".o_pan_discard");
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    ok(await phone.sent(), "gone when they say so");
});

add("O393", "the office wrote on the same order: they choose", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.page.locator("#notes").fill("Mine");
    await w.admin.rpc("fsm.order", "write", [[id], { resolution: "<p>Of the office</p>" }]);
    await phone.online();
    await phone.page.waitForSelector(".o_pan_theirs");
    await shot(phone.page, "off-theirs");
    ok(/Of the office/.test(await phone.page.locator(".o_pan_theirs").innerText()), "both are shown");
    ok(/Of the office/.test((await read(id)).resolution), "nothing was overwritten");
    await phone.tap(".o_pan_use_mine");
    ok(await phone.sent(), "sent");
    ok(/Mine/.test((await read(id)).resolution), "mine");
});

add("O394", "signed for something the office changed: sign again", async (ok) => {
    const id = await w.s.order({ description: "<p>One boiler</p>" });
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.tap(".o_pan_sign");
    await phone.sign("Ada");
    await phone.tap(".o_pan_finish");
    await w.admin.rpc("fsm.order", "write", [[id], { description: "<p>Two boilers</p>" }]);
    await phone.online();
    await phone.page.waitForSelector(".text-bg-danger");
    const after = await read(id);
    ok(!after.signature && !after.is_closed, "not signed, not done");
    await phone.order(id);
    ok(/The request/.test(await phone.page.locator(".o_pan_reason").first().innerText()), "it says what changed");
    await phone.tap(".o_pan_discard_all");
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    await phone.page.waitForSelector(".o_pan_sign");
    ok(await until(() => phone.page.getByText("Two boilers").count()), "the new request is there");
    await phone.tap(".o_pan_sign");
    await phone.sign("Ada");
    await phone.tap(".o_pan_finish");
    ok(await phone.sent(), "sent");
    ok((await read(id)).is_closed, "done");
});

add("O395", "two technicians on one phone", async (ok) => {
    const mine = await job({ pan_title: "Of Tess" });
    await job({ pan_title: "Of Otto", person_id: w.s.otto });
    const phone = await Phone.of("tess");
    await phone.order(mine);
    await phone.offline();
    await phone.page.locator("#notes").fill("Written by Tess");
    await phone.page.waitForSelector(".o_pan_waiting");
    // The network is back only for the log out.
    await phone.context.route("**/field-service/action", (route) => route.abort());
    await phone.online();
    await phone.page.goto(`${L.U}/web/session/logout`);
    await phone.page.goto(PAGE);
    await phone.page.waitForSelector(".o_pan_login");
    ok(!(await phone.page.getByText("Of Tess").count()), "logged out: nothing is shown");
    await shot(phone.page, "off-logged-out");
    await phone.context.unroute("**/field-service/action");
    await phone.login("otto");
    ok(await phone.page.getByText("Of Otto").count(), "Otto sees theirs");
    ok(!(await phone.page.getByText("Of Tess").count()), "and not that of Tess");
    ok(await phone.page.locator(".o_pan_others").count(), "something of somebody else waits");
    await new Promise((r) => setTimeout(r, 3000));
    ok(!(await read(mine)).resolution, "it is not sent as Otto");
    const kept = await phone.page.evaluate(() => new Promise((resolve) => {
        const ask = indexedDB.open("pan_field_service_offline");
        ask.onsuccess = () => {
            const all = ask.result.transaction("orders").objectStore("orders").getAll();
            all.onsuccess = () => (ask.result.close(), resolve(all.result.map((o) => o.data.title)));
        };
    }));
    ok(!kept.includes("Of Tess"), "the orders of Tess are off the phone");
    await phone.page.goto(`${L.U}/web/session/logout`);
    await phone.login("tess");
    ok(await phone.sent(), "back again: sent");
    ok(/Written by Tess/.test((await read(mine)).resolution), "as Tess");
});

add("O396", "the session expired: log in, and nothing is lost", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.page.locator("#notes").fill("Before the session ended");
    await phone.page.waitForSelector(".o_pan_waiting");
    await phone.context.clearCookies({ name: "session_id" });
    await phone.online();
    await phone.page.waitForSelector(".o_pan_login");
    ok((await phone.page.locator("#notes").inputValue()) === "Before the session ended", "the work is still shown");
    ok((await phone.waiting()).length === 1, "the queue is kept");
    await shot(phone.page, "off-expired");
    await phone.tap(".o_pan_login a");
    await phone.page.fill("#login", "tess");
    await phone.page.fill("#password", "tess");
    await phone.page.click("button[type=submit]");
    await phone.page.waitForURL(/field-service/);
    ok(await phone.sent(), "sent after the log in");
    ok(/Before the session/.test((await read(id)).resolution), "on the order");
});

add("O397", "two tabs send it once", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    const second = await phone.context.newPage();
    phone.watch(second);
    await second.goto(`${PAGE}#${id}`);
    await second.waitForSelector(".o_pan_start");
    await phone.offline();
    await phone.tap(".o_pan_start");
    ok(await until(() => second.locator(".o_pan_stop").count()), "the other tab sees it");
    await phone.page.locator(".o_pan_take_photo").setInputFiles(picture);
    await second.locator(".o_pan_thumb").waitFor();
    const keys = [];
    phone.context.on("request", (r) => r.url().endsWith("/field-service/action") && keys.push(r.postDataJSON().params.action.key));
    await phone.online();
    ok(await phone.sent(), "sent");
    const after = await read(id);
    ok(after.pan_photo_ids.length === 1 && after.pan_clock_ids.length === 1, "once");
    ok(new Set(keys).size === keys.length, `${keys.length} requests`);
    await stop(id);
});

add("O398", "two phones of one technician", async (ok) => {
    const id = await job();
    const one = await Phone.of("tess"), two = await Phone.of("tess");
    for (const phone of [one, two]) {
        await phone.order(id);
        await phone.offline();
        await phone.tap(".o_pan_start");
        await phone.page.waitForSelector(".o_pan_stop");
        await phone.page.locator(".o_pan_take_photo").setInputFiles(picture);
        await phone.page.waitForSelector(".o_pan_thumb");
    }
    await one.online();
    ok(await one.sent(), "the first");
    await two.online();
    await until(async () => (await two.waiting()).every((e) => e.refused) || !(await two.waiting()).length);
    const after = await read(id);
    ok(after.pan_clock_ids.length === 1, "one clock");
    ok(after.pan_photo_ids.length >= 1, `${after.pan_photo_ids.length} photos`);
    await stop(id);
});

add("O399", "what is asked for is asked for without a network too", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.tap(".o_pan_finish");
    await phone.page.waitForSelector(".o_pan_message");
    ok(!(await phone.waiting()).length, "no signature, not done");
    await phone.tap(".o_pan_sign");
    ok(await until(async () => (await phone.page.locator(".o_pan_missing").count()) === 2), "two questions are marked");
    await shot(phone.page, "off-missing");
    await phone.question("Pressure").locator("input").fill("a lot");
    await phone.question("Valve closed").locator(".o_pan_no").tap();
    await phone.tap(".o_pan_sign");
    ok(!(await phone.page.locator(".o_pan_pad").count()), "no number, no signature");
    await phone.tap(".o_pan_cant_do");
    await phone.page.waitForSelector(".o_pan_over");
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    ok(await until(() => phone.page.locator(".o_pan_over .text-danger").count()), "a reason is asked");
    await shot(phone.page, "off-cant-do");
    await phone.page.locator(".o_pan_over textarea").fill("Nobody home");
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    await phone.page.waitForSelector(".o_pan_card");
    await phone.online();
    ok(await phone.sent(), "sent");
    const after = await read(id);
    ok(!after.signature && after.stage_id, after.stage_id[1]);
});

add("O400", "another version on the server keeps what waits", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.page.locator("#notes").fill("Of the old version");
    await phone.page.waitForSelector(".o_pan_waiting");
    await phone.restart();
    await phone.context.route("**/field-service/action", (route) => route.abort());
    const swapped = await phone.context.newPage();
    const names = () => swapped.evaluate(() => caches.keys());
    // Another page is another version, as after an update of the module.
    const [view] = await w.admin.rpc("ir.ui.view", "search_read", [[["key", "=", "pan_field_service_offline.today"]], ["arch_db"]]);
    await w.admin.rpc("ir.ui.view", "write", [[view.id], { arch_db: view.arch_db.replace("</head>", `<meta name="version" content="${L.RUN}"/></head>`) }]);
    await phone.online();
    await swapped.goto(PAGE);
    const [old] = await names();
    await swapped.evaluate(async () => (await navigator.serviceWorker.getRegistration("/field-service/")).update());
    ok(await until(async () => (await names()).length === 1 && (await names())[0] !== old), "the new one is there, the old one is gone");
    ok((await phone.waiting()).length === 1, "the queue is still there");
    await phone.context.unroute("**/field-service/action");
    await swapped.close();
    await phone.offline();
    await phone.restart();
    ok(await phone.page.locator(`meta[content="${L.RUN}"]`).count(), "the new page opens without a network");
    ok(await phone.page.locator(".o_pan_waiting").count(), "with what waits");
    await phone.online();
    ok(await phone.sent(), "and sends it");
    ok(/Of the old version/.test((await read(id)).resolution), "on the order");
});

add("O401", "from My work today, and back", async (ok) => {
    const id = await job();
    const phone = await Phone.of(null);
    const { page } = phone;
    await page.goto(`${L.U}/web/login`);
    await page.fill("#login", "tess");
    await page.fill("#password", "tess");
    await page.click("button[type=submit]");
    await page.waitForSelector(".o_navbar");
    // Odoo asks before it opens the first screen, when that is a server action.
    await page.waitForSelector(".o_pan_offline a, #o_server_action_dont_ask_again");
    if (await page.locator("#o_server_action_dont_ask_again").count()) await page.getByText("Confirm", { exact: true }).tap();
    await page.waitForSelector(".o_pan_offline a");
    await shot(page, "off-button");
    // They never opened the page itself: My work today took the work along.
    ok(await until(() => page.evaluate(async () => (await caches.keys()).some((name) => name.startsWith("pan-field-service-")) && (await indexedDB.databases()).length > 0)), "taken along");
    await new Promise((r) => setTimeout(r, 1500));
    await phone.offline();
    await phone.restart();
    ok(await phone.page.locator(`[data-id="${id}"]`).count(), "it opens cold");
    await phone.online();
    await phone.order(id);
    await phone.page.waitForSelector(".o_pan_full");
    await phone.tap(".o_pan_full");
    await phone.page.waitForSelector(".o_form_view h1");
    ok(phone.page.url().includes(String(id)), "the full order opens");
});

add("O402", "in Dutch, and on a wide screen", async (ok) => {
    const admin = w.admin;
    const wizard = await admin.rpc("base.language.install", "create", [[{ lang_ids: [[6, 0, await admin.rpc("res.lang", "search", [[["code", "=", "nl_NL"]]], { context: { active_test: false } })]] }]]);
    await admin.rpc("base.language.install", "lang_install", [wizard]);
    await admin.rpc("res.users", "write", [[w.s.users.tess], { lang: "nl_NL" }]);
    try {
        const id = await job();
        const phone = await Phone.of("tess", { viewport: { width: 1440, height: 900 }, isMobile: false, deviceScaleFactor: 1 });
        await phone.page.getByText("Mijn werk vandaag").waitFor();
        ok(await phone.page.getByText("Verbonden").count(), "Dutch at the first visit");
        await shot(phone.page, "off-dutch-list");
        await phone.offline();
        await phone.restart();
        ok(await phone.page.getByText("Geen verbinding").count(), "and without a network");
        await phone.order(id);
        await shot(phone.page, "off-dutch-order", { fullPage: true });
        await phone.question("Pressure").locator("input").fill("1.500");
        ok(await until(() => phone.page.getByText("Is dit 1,5 of 1500?").count()), "which number");
        ok(!(await phone.page.getByText(/^(Start|Sign|Finish|Materials|Photos|Customer)$/).filter({ hasNotText: "Start" }).count()), "no English left");
        const wide = await phone.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
        ok(wide, "nothing sticks out");
    } finally {
        await admin.rpc("res.users", "write", [[w.s.users.tess], { lang: "en_US" }]);
    }
});

add("O403", "a clock nobody stopped asks when they did", async (ok) => {
    const id = await w.s.order({});
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.tap(".o_pan_start");
    await phone.page.waitForSelector(".o_pan_stop");
    const start = Date.now();
    // Another day each run: nobody works the same hours twice. Under 14 days: the phone keeps nothing older.
    await phone.page.clock.setFixedTime(start + (20 + Math.random() * 300) * 3600e3);
    await phone.tap(".o_pan_stop");
    await phone.page.waitForSelector("#ask");
    const local = (ms) => new Date(ms).toLocaleString("sv", { timeZone: "Europe/Amsterdam" }).slice(0, 16).replace(" ", "T");
    await phone.page.locator("#ask").fill(local(start - 3600e3));
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    ok(await until(() => phone.page.locator(".o_pan_over .text-danger").count()), "not before the start");
    await shot(phone.page, "off-forgotten");
    await phone.page.locator("#ask").fill(local(start + 2 * 3600e3));
    await phone.page.locator(".o_pan_over .btn-primary").tap();
    await phone.page.waitForSelector(".o_pan_start");
    await phone.online();
    ok(await phone.sent(), "sent");
    const { pan_duration, pan_clock_ids } = await read(id);
    ok(Math.abs(pan_duration - 2) < 0.05 && !pan_clock_ids.length, `${pan_duration} hours`);
});

add("O404", "sent in the background, with the page away", async (ok) => {
    const id = await job();
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    await phone.page.locator("#notes").fill("From the background");
    await phone.page.waitForSelector(".o_pan_waiting");
    const other = await phone.context.newPage();
    const cdp = await phone.context.newCDPSession(other);
    let registration;
    cdp.on("ServiceWorker.workerRegistrationUpdated", ({ registrations }) => {
        const ours = registrations.find((r) => r.scopeURL.endsWith("/field-service/"));
        registration = ours?.registrationId || registration;
    });
    await cdp.send("ServiceWorker.enable");
    await until(() => registration);
    await phone.page.close();
    phone.page = other;
    await phone.online();
    // What the browser does when the network is back.
    await cdp.send("ServiceWorker.dispatchSyncEvent", { origin: L.U, registrationId: registration, tag: "pan-fsm-send", lastChance: false });
    ok(await until(async () => /From the background/.test((await read(id)).resolution || "")), "on the order without the page");
});

add("O405", "one thing the server chokes on does not hold up the rest", async (ok) => {
    const bad = await job(), good = await job();
    const phone = await Phone.of("tess");
    await phone.order(bad);
    await phone.offline();
    await phone.page.locator("#notes").fill("Chokes");
    await phone.order(good);
    await phone.page.locator("#notes").fill("Goes on");
    await phone.context.route("**/field-service/action", async (route) => {
        if (route.request().postDataJSON().params.action.order !== bad) return route.continue();
        await route.fulfill({ json: { jsonrpc: "2.0", id: 1, error: { code: 0, message: "Odoo Server Error", data: { name: "builtins.KeyError" } } } });
    });
    await phone.online();
    ok(await until(async () => {
        await phone.page.evaluate(() => window.dispatchEvent(new Event("online")));
        await new Promise((r) => setTimeout(r, 300));
        return /Goes on/.test((await read(good)).resolution || "");
    }), "the other order is sent");
    await phone.context.unroute("**/field-service/action");
    await phone.order(bad);
    await phone.tap(".o_pan_again");
    ok(await phone.sent(), "and this one after Try again");
    ok(/Chokes/.test((await read(bad)).resolution), "on the order");
});

add("O406", "two taps for one: started, signed and finished once", async (ok) => {
    const id = await w.s.order({}), next = await w.s.order({});
    const phone = await Phone.of("tess");
    await phone.order(id);
    await phone.offline();
    const twice = async (selector) => {
        const box = await phone.page.locator(selector).first().boundingBox();
        for (const wait of [150, 0]) {
            await phone.page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
            await phone.page.waitForTimeout(wait);
        }
    };
    await twice(".o_pan_start");
    await phone.page.waitForTimeout(900);
    ok(await phone.page.locator(".o_pan_stop").count(), "the clock runs");
    await twice(".o_pan_stop");
    await phone.page.waitForTimeout(900);
    ok(await phone.page.locator(".o_pan_start").count(), "and stands still");
    const kinds = (await phone.waiting()).map((entry) => entry.kind);
    ok(kinds.filter((k) => k === "start").length === 1 && kinds.filter((k) => k === "stop").length === 1, kinds.join(" "));
    await phone.tap(".o_pan_sign");
    await phone.sign("Ada Customer");
    await phone.page.locator(".o_pan_finish").first().scrollIntoViewIfNeeded();
    await twice(".o_pan_finish");
    await phone.page.waitForTimeout(900);
    ok(!new URL(phone.page.url()).hash.includes(next), "the second tap opened no other order");
    await phone.online();
    ok(await phone.sent(), "sent");
    ok((await read(id)).is_closed && !(await read(next)).is_closed, "one order is done, the other is untouched");
});

add("O407", "one order asks something: solved, the other goes as well", async (ok) => {
    const first = await job(), second = await job();
    const phone = await Phone.of("tess");
    await phone.order(first);
    await phone.offline();
    await phone.page.locator("#notes").fill("Mine");
    await phone.order(second);
    await phone.page.locator("#notes").fill("Of the second");
    await w.admin.rpc("fsm.order", "write", [[first], { resolution: "<p>Of the office</p>" }]);
    let refuse = true;
    await phone.context.route("**/field-service/action", async (route) => {
        if (!refuse || route.request().postDataJSON().params.action.order !== second) return route.continue();
        await route.fulfill({ json: { jsonrpc: "2.0", id: 1, result: { refused: "Not now" } } });
    });
    await phone.online();
    ok(await until(async () => (await phone.waiting()).filter((e) => e.refused || e.theirs).length === 2), "both wait");
    refuse = false;
    await phone.order(first);
    await phone.tap(".o_pan_use_mine");
    ok(await phone.sent(), "sent, without a tap on the second");
    ok(/Mine/.test((await read(first)).resolution) && /Of the second/.test((await read(second)).resolution), "both on their order");
});

add("O505", "a question that depends on another, without a network", async (ok) => {
    const q = (key, name, question_type, more = {}) => [0, 0, { key, name, question_type, ...more }];
    const [template] = await w.admin.rpc("pan.fsm.worksheet.template", "create", [[{
        name: "Leak check",
        question_ids: [
            q("leak", "Leak found?", "check", { required: true }),
            q("sort", "Sort", "choice", { condition_key: "leak", condition_values: ["yes"], option_ids: [[0, 0, { key: "gas", name: "Gas" }], [0, 0, { key: "water", name: "Water" }]] }),
            q("litres", "Litres a day", "number", { required: true, condition_key: "sort", condition_values: ["water"] }),
        ].map((line, i) => (line[2].sequence = i, line)),
    }]]);
    const id = await w.s.order({ pan_title: "Leak check" });
    await w.admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: template }]]);
    const phone = await Phone.of("tess");
    await phone.offline();
    await phone.restart();
    await phone.order(id);
    const names = () => phone.page.locator(".o_pan_worksheet .o_pan_answer > label").allInnerTexts();
    const is = (want) => until(async () => (await names()).map((n) => n.replace(" *", "")).join() === want, 5000);
    ok(await is("Leak found?"), String(await names()));
    await phone.question("Leak found?").locator(".o_pan_yes").tap();
    ok(await is("Leak found?,Sort"), String(await names()));
    await phone.question("Sort").getByText("Water").tap();
    ok(await is("Leak found?,Sort,Litres a day"), String(await names()));
    await shot(phone.page, "off-condition", { fullPage: true });
    await phone.tap(".o_pan_sign");
    ok(await until(() => phone.page.getByText("Answer these questions first: Litres a day").count(), 5000), "asked before signing");
    await phone.question("Litres a day").locator("input").fill("1.8.5");
    await phone.question("Leak found?").locator(".o_pan_no").tap();
    ok(await is("Leak found?"), "all of the chain is gone");
    await phone.restart();
    await phone.order(id);
    ok(await is("Leak found?"), "also after closing");
    await phone.question("Leak found?").locator(".o_pan_yes").tap();
    ok(await is("Leak found?,Sort,Litres a day"), "what was chosen is back");
    await phone.question("Litres a day").locator("input").fill("1.8.5");
    await phone.question("Leak found?").locator(".o_pan_no").tap();
    ok(await is("Leak found?"), "hidden with something that is no number");
    await phone.tap(".o_pan_sign");
    await phone.sign("Ada Customer");
    await phone.tap(".o_pan_finish");
    await phone.online();
    ok(await phone.sent(), "sent");
    ok((await read(id)).is_closed, "signed and done");
});

L.run(scenarios);
