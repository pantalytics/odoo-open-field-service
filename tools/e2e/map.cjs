// The map of work orders. The pictures of the map and the service for addresses are stubs: nothing goes out.
// GEO_HOST: where Odoo reaches this machine, when it runs in a container.
const http = require("http");
const L = require("./lib.cjs");
const { RUN } = L;
let admin, s, pia, tess, geo;
const asked = [];
const MAP = "action-pan_field_service.action_map";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await sleep(200)) if (await fn()) return true;
    return false;
};
// 11:00 and so on today, in the zone of the users.
const at = (hour, minute = 0) => {
    const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Amsterdam" }).format(new Date());
    const guess = new Date(`${day}T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00Z`);
    const there = +new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Amsterdam", hour: "2-digit", hourCycle: "h23" }).format(guess);
    return L.utc(new Date(+guess - (there - hour) * 3600e3));
};
const shot = (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
const TILE = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4+vHTfwAJWAPudOIVXQAAAABJRU5ErkJggg==", "base64");
const stub = async (page, tiles = true) => {
    page.tiles = [];
    page.outside = [];
    await page.context().route((url) => url.origin !== new URL(L.U).origin, async (route) => {
        const url = route.request().url();
        if (/^(data|blob):/.test(url)) return route.continue();
        page.outside.push(url);
        if (!/tile\.openstreetmap\.org/.test(url)) return route.fulfill({ status: 200, body: "stub" });
        page.tiles.push(await route.request().allHeaders());
        return tiles ? route.fulfill({ status: 200, contentType: "image/png", body: TILE }) : route.abort();
    });
};
const toMap = async (page, small) => {
    if (small) {
        await page.locator(".o_cp_switch_buttons .dropdown-toggle, .o_cp_switch_buttons button").first().click();
        await page.locator(".dropdown-item", { hasText: "Map" }).click();
    } else await page.click(".o_switch_view.o_pan_map");
    await page.waitForSelector(".o_pan_map .leaflet-container");
    await sleep(600);
};
const today = async (page) => {
    await page.goto(`${L.U}/odoo`);
    // Odoo asks before it runs a server action from an address.
    await page.locator(".o_pan_fsm_today, .modal .btn-primary, footer .btn-primary, .o_technical_modal .btn-primary").first().waitFor();
    if (!(await page.locator(".o_pan_fsm_today").count())) await page.locator("button", { hasText: "Confirm" }).click();
    await page.waitForSelector(".o_pan_fsm_today");
};
const place = async (name, lat, lng, vals = {}) => {
    const [partner] = await admin.rpc("res.partner", "create", [[{ name, is_company: true, street: `${name} street 1`, zip: "1015 CJ", city: "Amsterdam", partner_latitude: lat, partner_longitude: lng, ...vals }]]);
    return (await admin.rpc("fsm.location", "create", [[{ partner_id: partner, owner_id: partner }]]))[0];
};
const pins = (page) => page.locator(".o_pan_map_marker").count();
const row = (page, text) => page.locator(".o_pan_map_stop", { hasText: text });
let day;

L.run([
    ["M01", "phone: the day on a map, numbered by time, and what has no place in the list", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        // Work of an earlier run is not in the way.
        const old = await admin.rpc("fsm.order", "search", [[["scheduled_date_start", ">=", at(0)], ["scheduled_date_start", "<=", at(23)]]]);
        if (old.length) await admin.rpc("fsm.order", "write", [old, { person_id: false, person_ids: [[5]], scheduled_date_start: "2020-01-01 08:00:00" }]);
        day = {
            canal: await place(`Canal ${RUN}`, 52.3759, 4.8897),
            park: await place(`Park ${RUN}`, 52.358, 4.8686),
            east: await place(`East ${RUN}`, 52.3614, 4.94),
            none: await place(`Nowhere ${RUN}`, 0, 0, { street: false }),
        };
        await s.order({ location_id: day.east, pan_title: "Pump", scheduled_date_start: at(14) });
        await s.order({ location_id: day.canal, pan_title: "Boiler", scheduled_date_start: at(8, 30) });
        await s.order({ location_id: day.park, pan_title: "Filter", scheduled_date_start: at(11) });
        await s.order({ location_id: day.none, pan_title: "Leak", scheduled_date_start: at(16) });
        tess = await L.login("tess", { phone: true });
        await stub(tess);
        await today(tess);
        ok(!tess.outside.length, "nothing goes out before the map is opened");
        await toMap(tess, true);
        await until(async () => (await pins(tess)) === 3);
        const rows = await tess.locator(".o_pan_map_stop .fw-bold").allInnerTexts();
        const numbers = await tess.locator(".o_pan_map_number").allInnerTexts();
        await shot(tess, "map-phone");
        ok((await pins(tess)) === 3 && numbers.join() === "1,2,3,4" && /Boiler/.test(rows[0]) && /Filter/.test(rows[1]) && /Pump/.test(rows[2]), rows.join() + numbers);
        ok(/No complete address/.test(await row(tess, "Leak").innerText()) && (await tess.locator(".leaflet-overlay-pane path").count()) === 1);
        ok(tess.tiles.length && tess.tiles.every((h) => h.referer === `${new URL(L.U).origin}/`) && /OpenStreetMap/.test(await tess.locator(".leaflet-control-attribution").innerText()), tess.tiles[0]?.referer);
        ok((await tess.evaluate(() => document.documentElement.scrollWidth)) <= 390 && !tess.errors.length, tess.errors.join());
    }],
    ["M02", "phone: tap a pin, Navigate, Open and back to the same map", async (ok) => {
        await tess.locator(".o_pan_map_marker").nth(1).tap();
        await tess.waitForSelector(".o_pan_map_open");
        await sleep(400);
        await shot(tess, "map-phone-open");
        const text = await tess.locator(".o_pan_map_open").innerText();
        const url = await tess.locator(".o_pan_map_navigate").getAttribute("href");
        ok(/Filter/.test(text) && /destination=Park/.test(url) && !(await tess.locator(".o_pan_map_move").count()), url);
        const before = await tess.locator(".leaflet-map-pane").boundingBox();
        await tess.locator(".o_pan_map_go").tap();
        await tess.waitForSelector(".o_pan_fsm_mobile, .o_form_view");
        ok(/Filter/.test(await tess.locator(".o_form_view").innerText()));
        await tess.goBack();
        await tess.waitForSelector(".o_pan_map_open");
        ok(/Filter/.test(await tess.locator(".o_pan_map_open").innerText()) && before);
    }],
    ["M03", "phone: pull the list up, and more stops than a phone takes are two routes", async (ok) => {
        const link = await tess.locator(".o_pan_map_routes a").getAttribute("href");
        const url = new URL(link);
        ok(url.searchParams.get("waypoints").split("|").length === 3 && /^Nowhere|^1015/.test(url.searchParams.get("destination")), link);
        const bar = await tess.locator(".o_pan_map_bar").boundingBox();
        await tess.mouse.move(195, bar.y + 15);
        await tess.mouse.down();
        await tess.mouse.move(195, bar.y - 150, { steps: 5 });
        await tess.mouse.up();
        const higher = await tess.locator(".o_pan_map_bar").boundingBox();
        ok(higher.y < bar.y - 100, `${bar.y} ${higher.y}`);
        for (const [i, name] of ["a", "b"].entries()) await s.order({ location_id: await place(`Extra ${name} ${RUN}`, 52.34 + i / 100, 4.9), pan_title: `Extra ${name}`, scheduled_date_start: at(17 + i) });
        await today(tess);
        await toMap(tess, true);
        const links = await tess.locator(".o_pan_map_routes a").evaluateAll((all) => all.map((a) => [a.innerText.trim(), a.href]));
        await shot(tess, "map-phone-two-routes");
        ok(links.length === 2 && /1 - 4/.test(links[0][0]) && /5 - 6/.test(links[1][0]) && /origin=/.test(links[1][1]), JSON.stringify(links));
    }],
    ["M04", "desk: every worker a colour, today, fold one, group by stage", async (ok) => {
        await s.order({ location_id: day.canal, person_id: s.otto, pan_title: "Otto one", scheduled_date_start: at(9) });
        await s.order({ location_id: day.east, person_id: s.otto, pan_title: "Otto two", scheduled_date_start: at(13) });
        await s.order({ location_id: day.park, person_id: false, pan_title: "Whose", scheduled_date_start: at(10) });
        await s.order({ location_id: day.park, pan_title: "Next week", scheduled_date_start: L.hours(24 * 7) });
        pia = await L.login("pia");
        await stub(pia);
        await pia.open(MAP);
        await pia.waitForSelector(".o_pan_map_stop");
        await until(async () => (await pins(pia)) === 8);
        await sleep(500);
        await shot(pia, "map-desk");
        const heads = await pia.locator(".o_pan_map_section header .fw-bold").allInnerTexts();
        const colors = await pia.locator(".o_pan_map_color").evaluateAll((all) => all.map((e) => e.style.backgroundColor));
        ok(/Otto/.test(heads[0]) && /Tess/.test(heads[1]) && /Unassigned/.test(heads[2]) && new Set(colors).size === 3, heads.join(" | "));
        ok((await pins(pia)) === 8 && !(await row(pia, "Next week").count()), `${await pins(pia)} pins`);
        await pia.locator(".o_pan_map_fold").first().click();
        await until(async () => (await pins(pia)) === 6);
        ok((await pins(pia)) === 6 && !(await row(pia, "Otto one").count()));
        await pia.locator(".o_pan_map_fold").first().click();
        await pia.click(".o_searchview_dropdown_toggler");
        await pia.locator(".o_group_by_menu select, .o_group_by_menu .o_add_custom_group_menu").first().selectOption("stage_id");
        await until(async () => /Scheduled/.test(await pia.locator(".o_pan_map_section header").first().innerText()));
        await pia.keyboard.press("Escape");
        await shot(pia, "map-desk-stage");
        ok((await pia.locator(".leaflet-overlay-pane path").count()) === 0 && !pia.errors.length, pia.errors.join());
    }],
    ["M05", "desk: two orders at one address, both to press", async (ok) => {
        await pia.open(MAP);
        await until(async () => (await pins(pia)) === 8);
        const found = [];
        for (const title of ["Boiler", "Otto one"]) {
            await pia.locator(`.o_pan_map_marker[title*="${title}"]`).click();
            await until(async () => (await pia.locator(".o_pan_map_open").innerText()).includes(title));
            found.push(await pia.locator(".o_pan_map_open").innerText());
        }
        ok(/Boiler/.test(found[0]) && /Otto one/.test(found[1]), found.join(" | "));
    }],
    ["M06", "desk: move a pin, or not", async (ok) => {
        const where = async () => (await admin.rpc("fsm.location", "read", [[day.canal], ["partner_latitude", "partner_longitude", "pan_geo_state"]]))[0];
        const before = await where();
        const drag = async () => {
            await pia.locator(".o_pan_map_open .o_pan_map_move").click();
            await sleep(400);
            const box = await pia.locator(".o_pan_map_mover").boundingBox();
            await pia.mouse.move(box.x + 14, box.y + 14);
            await pia.mouse.down();
            await pia.mouse.move(box.x + 100, box.y + 80, { steps: 8 });
            await pia.mouse.up();
        };
        await drag();
        await shot(pia, "map-desk-move");
        await pia.locator(".o_pan_map_moving button", { hasText: "Discard" }).click();
        ok(JSON.stringify(await where()) === JSON.stringify(before), "Discard changes nothing");
        await drag();
        await pia.locator(".o_pan_map_moving button", { hasText: "Save" }).click();
        await until(async () => (await where()).pan_geo_state === "hand");
        const after = await where();
        ok(after.partner_latitude < before.partner_latitude && after.partner_longitude > before.partner_longitude && !(await pia.locator(".o_pan_map_mover").count()), JSON.stringify(after));
        ok(/destination=52\.\d+%2C4\./.test(await pia.locator(".o_pan_map_open .o_pan_map_navigate").getAttribute("href")) && !pia.errors.length, pia.errors.join());
    }],
    ["M07", "a customer whose name is HTML", async (ok) => {
        const bad = `<img src=x onerror="window.hacked=1">${RUN}`;
        await s.order({ location_id: await place(bad, 52.39, 4.91), pan_title: bad, scheduled_date_start: at(12) });
        await pia.open(MAP);
        await until(async () => (await pins(pia)) === 9);
        await pia.locator(`.o_pan_map_marker[title*="onerror"]`).click();
        await sleep(300);
        ok((await pia.locator(".o_pan_map_open").innerText()).includes("<img") && !(await pia.evaluate(() => window.hacked)));
    }],
    ["M08", "without pictures of the map the pins and the list are there", async (ok) => {
        const page = await L.login("pia");
        await stub(page, false);
        await page.open(MAP);
        await until(async () => (await page.locator(".o_pan_map_note").count()) === 1);
        await shot(page, "map-desk-no-tiles");
        ok((await pins(page)) === 9 && (await page.locator(".o_pan_map_stop").count()) === 10 && !page.errors.length, page.errors.join());
        await page.context().close();
    }],
    ["M09", "an address is looked up, one that is not there is said, and repaired", async (ok) => {
        const host = process.env.GEO_HOST || "127.0.0.1";
        geo = http.createServer((req, res) => {
            const q = new URL(req.url, "http://x").searchParams.get("q");
            asked.push([Date.now(), q]);
            res.setHeader("Content-Type", "application/json");
            res.end(JSON.stringify(/^Wrong/.test(q) ? [] : [{ lat: "52.40", lon: "4.92", place_rank: 30 }]));
        });
        await new Promise((r) => geo.listen(0, process.env.GEO_HOST ? "0.0.0.0" : host, r));
        await admin.rpc("ir.config_parameter", "set_param", ["pan_field_service.geocoder_url", `http://${host}:${geo.address().port}/`]);
        const cron = (await admin.rpc("ir.model.data", "search_read", [[["module", "=", "pan_field_service"], ["name", "=", "cron_geo_look_up"]], ["res_id"]]))[0].res_id;
        const right = await place(`Right ${RUN}`, 0, 0);
        const wrong = await place(`Wrong ${RUN}`, 0, 0);
        await s.order({ location_id: right, pan_title: "Right place", scheduled_date_start: at(18) });
        const id = await s.order({ location_id: wrong, pan_title: "Wrong place", scheduled_date_start: at(19) });
        ok(!asked.length);
        await pia.open(MAP);
        await pia.waitForSelector(".o_pan_map_marker");
        const before = await pins(pia);
        await until(async () => (await admin.rpc("fsm.location", "read", [[wrong], ["pan_geo_state"]]))[0].pan_geo_state === "wanted");
        await admin.rpc("ir.cron", "method_direct_trigger", [[cron]]);
        const came = await until(async () => (await pins(pia)) === before + 1, 12000);
        await until(async () => /Address not found/.test(await row(pia, "Wrong place").innerText()), 12000);
        const said = await row(pia, "Wrong place").innerText();
        await shot(pia, "map-desk-not-found");
        const ours = asked.filter(([, q]) => q.includes(RUN));
        ok(came && /Address not found/.test(said) && ours.length === 2 && ours[1][0] - ours[0][0] >= 1000, `${said} ${JSON.stringify(ours)}`);
        await pia.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        await pia.waitForSelector(".alert-warning");
        await shot(pia, "order-address-not-found");
        ok(/was not found on the map/.test(await pia.locator(".alert-warning").first().innerText()));
        await admin.rpc("fsm.location", "write", [[wrong], { street: `Better ${RUN} 1` }]);
        await admin.rpc("ir.cron", "method_direct_trigger", [[cron]]);
        const [now] = await admin.rpc("fsm.location", "read", [[wrong], ["pan_geo_state", "partner_latitude"]]);
        ok(now.pan_geo_state === "found" && now.partner_latitude > 52, JSON.stringify(now));
        geo.close();
        await admin.rpc("ir.config_parameter", "set_param", ["pan_field_service.geocoder_url", false]);
    }],
    ["M10", "500 orders", async (ok) => {
        const all = [];
        for (let i = 0; i < 100; i++) all.push(await place(`Many ${i} ${RUN}`, 52 + (i % 10) / 20, 4.5 + Math.floor(i / 10) / 10));
        for (let part = 0; part < 500; part += 50) await admin.rpc("fsm.order", "create", [Array.from({ length: 50 }, (_, j) => part + j).map((i) => ({ location_id: all[i % 100], person_id: i % 2 ? s.tess : s.otto, pan_title: `Many ${i}`, scheduled_date_start: at(6 + (i % 15), i % 60), scheduled_duration: 1 }))]);
        const start = Date.now();
        await pia.open(MAP);
        const all500 = await until(async () => (await pins(pia)) >= 500, 20000);
        const took = Date.now() - start;
        await shot(pia, "map-desk-500");
        // Off today, or the scenarios that run after these find a full day.
        const many = await admin.rpc("fsm.order", "search", [[["pan_title", "=like", "Many %"], ["scheduled_date_start", ">=", at(0)]]]);
        for (let part = 0; part < many.length; part += 100) await admin.rpc("fsm.order", "write", [many.slice(part, part + 100), { person_id: false, scheduled_date_start: "2020-01-01 08:00:00" }]);
        ok(all500 && took < 8000 && !pia.errors.length, `${took} ms ${pia.errors.join()}`);
    }],
]);
