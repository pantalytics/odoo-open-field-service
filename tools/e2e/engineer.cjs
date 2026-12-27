// The technician's day on a phone. ODOO_URL, and ODOO_PSQL (a command that takes SQL) for E09.
const { execSync } = require("child_process");
const L = require("./lib.cjs");
let admin, s, tess;

const openOrder = async (page, id) => {
    await page.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
    await page.waitForSelector(".o_form_view h1");
};
const stopAll = async () => {
    const running = await admin.rpc("fsm.order", "search", [[["pan_timer_running", "=", true]]]);
    for (const id of running) await admin.rpc("fsm.order", "action_cancel", [[id]]);
};
const fresh = async (title, vals = {}) => {
    await stopAll();
    const id = await s.order({ pan_title: `${title} ${L.RUN}`, ...vals });
    await openOrder(tess, id);
    return id;
};
const press = async (page, name) => {
    const button = page.locator(`button[name=${name}]:visible`);
    await button.scrollIntoViewIfNeeded();
    await button.tap();
};
const dialog = async (page) => {
    await page.waitForSelector(".modal .modal-body", { timeout: 15000 });
    await page.waitForTimeout(300);
    return (await page.locator(".modal").last().innerText()).trim();
};
const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 300)))
        if (await fn()) return true;
    return false;
};
const sign = async (page, name) => {
    if (await page.locator("button[name=pan_action_sign]:visible").count()) {
        await press(page, "pan_action_sign");  // the clock stops, and the time is there to read
        await page.waitForSelector("div[name=signature]:visible");
    }
    await page.locator("div[name=signed_by] input").fill(name);
    await page.locator("div[name=signature] .o_signature, div[name=signature] img").first().tap();
    await page.waitForSelector(".modal canvas");
    await page.waitForTimeout(800);
    await page.locator(".modal footer .btn-primary").tap();
    await page.waitForSelector(".modal", { state: "detached" });
};
const note = async (page, text) => {
    await page.locator("div[name=resolution] .odoo-editor-editable").tap();
    await page.keyboard.type(text);
};
const material = async (page, name) => {
    await page.locator("div[name=pan_material_ids] .o_field_x2many_list_row_add a").tap();
    await page.locator("div[name=pan_material_ids] div[name=product_id] input").tap();
    await page.locator(".modal .o_kanban_record").first().waitFor();
    await page.locator(".modal .o_control_panel button:has(.oi-search), .modal .o_control_panel button:has(.fa-search)").first().tap().catch(() => {});
    await page.locator(".modal .o_searchview_input").fill(name);
    // Enter before the menu is there searches nothing.
    await page.locator(".o_searchview_autocomplete .o-dropdown-item").first().waitFor();
    await page.keyboard.press("Enter");
    await page.locator(".modal .o_kanban_record", { hasText: name }).first().tap();
    await page.waitForSelector(".modal", { state: "detached" });
};
const photo = async (page, name) => {
    await page.locator("div[name=pan_photo_ids]").getByText("Add Photos").tap();
    await page.waitForSelector(".modal");
    await page.locator(".modal input[type=file]").setInputFiles({ name: "photo.png", mimeType: "image/png", buffer: L.PNG });
    await page.locator(".modal div[name=name] input").fill(name);
    await page.waitForTimeout(500);
    await page.locator(".modal").getByText("Save & Close").tap();
    await page.waitForSelector(".modal", { state: "detached" });
};
// The server does what is asked, and the connection drops before its answer is there.
const loseAnswer = async (page, url, act) => {
    let lost = false;
    const drop = async (route) => {
        if (lost) return route.continue().catch(() => {});
        lost = true;
        await route.fetch().catch(() => {});
        await route.abort("connectionreset").catch(() => {});
    };
    await page.route(url, drop);
    await act();
    await until(() => lost);
    await page.waitForTimeout(4500);  // it says so, and that it is back
    await page.unroute(url, drop);
};
const reports = (id) => admin.rpc("mail.message", "search_count", [[
    ["model", "=", "fsm.order"], ["res_id", "=", id], ["attachment_ids", "!=", false], ["message_type", "=", "comment"]]]);

L.run([
    ["E01", "signs in on My work today, with customer and address", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        await stopAll();
        const id = await s.order({ pan_title: `First ${L.RUN}` });
        const name = (await s.read(id, ["name"])).name;
        tess = await L.login("tess", { phone: true });
        const card = tess.locator(".o_kanban_record", { hasText: name });
        await card.waitFor();
        const text = await card.innerText();
        ok(text.includes("Keizersgracht 1") && text.includes("Bakery"), text.replace(/\n/g, " / "));
    }],
    ["E02", "the whole job: start, note, material, photo, signature, finish, next job", async (ok) => {
        const [product] = await admin.rpc("product.product", "create", [[{ name: `Valve ${L.RUN}`, type: "consu", list_price: 12 }]]);
        const next = await s.order({ pan_title: `Next ${L.RUN}` });
        const id = await fresh("Whole");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await note(tess, "Cleaned the burner");
        await material(tess, `Valve ${L.RUN}`);
        await tess.locator("div[name=pan_material_ids] div[name=quantity] input").fill("2");
        await photo(tess, "The burner");
        await sign(tess, "Ada Lovelace");
        await press(tess, "pan_action_finish");
        const listed = await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 }).then(() => true, () => false);
        const said = await tess.locator(".o_notification").innerText().catch(() => "");
        const r = await s.read(id, ["is_closed", "resolution", "signed_by", "pan_photo_count", "pan_material_ids", "date_start", "date_end", "pan_timer_running"]);
        const [m] = await admin.rpc("pan.fsm.material", "read", [r.pan_material_ids, ["product_id", "quantity"]]);
        const moved = await admin.rpc("stock.move", "search_read", [[["product_id", "=", product], ["state", "=", "done"]], ["quantity"]]);
        ok(r.is_closed && r.resolution.includes("burner") && r.signed_by === "Ada Lovelace" && r.pan_photo_count === 1 &&
            m.product_id[0] === product && m.quantity === 2 && moved.length === 1 && moved[0].quantity === 2 && r.date_start && r.date_end && !r.pan_timer_running, JSON.stringify(r));
        ok(listed && said.includes("is done"), `back on the list, told: ${said.replace(/\n/g, " ")}`);
        ok((await reports(id)) === 1, "one report");
        ok(await tess.locator(".o_kanban_record", { hasText: `Next ${L.RUN}` }).count(), "the next job is there");
        await admin.rpc("fsm.order", "action_cancel", [[next]]);
    }],
    ["E03", "two quick taps on Start are one start", async (ok) => {
        const id = await fresh("Double");
        await tess.locator("button[name=pan_action_start]").dblclick();
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        ok(!(await tess.locator(".modal").count()) && (await s.read(id, ["pan_timer_running"])).pan_timer_running);
    }],
    ["E04", "finished in one tab, finished again in the other: one report, a clear message", async (ok) => {
        const id = await fresh("Tabs");
        await sign(tess, "Ada");
        await tess.locator(".o_form_button_save").tap().catch(() => {});
        await until(async () => (await s.read(id, ["signed_by"])).signed_by);
        const second = await tess.context().newPage();
        await openOrder(second, id);
        await press(tess, "pan_action_finish");
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        await press(second, "pan_action_finish");
        await second.waitForSelector(".o_pan_fsm_today", { timeout: 15000 });
        const text = await second.locator(".o_notification").innerText();
        ok(text.includes("already closed") && (await reports(id)) === 1, text.replace(/\n/g, " "));
        await second.close();
    }],
    ["E05", "a note typed in a tab from before the signature does not change what was signed", async (ok) => {
        const id = await fresh("Old tab");
        await admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Ada" }]);
        await tess.rpc("fsm.order", "pan_action_finish", [[id]]);
        await note(tess, "Something else");
        await tess.locator(".o_form_button_save").tap();
        const text = await dialog(tess);
        const saved = (await s.read(id, ["resolution"])).resolution;
        ok(text.includes("The customer signed") && !saved, text.replace(/\n/g, " "));
    }],
    ["E06", "no network at Stop: it says so, and Stop works when it is back", async (ok) => {
        const id = await fresh("Offline");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await tess.context().setOffline(true);
        await press(tess, "pan_action_stop");
        await tess.waitForTimeout(2500);
        const told = await tess.locator(".o_notification, .modal").allInnerTexts();
        ok(told.join(" ").match(/connection|offline/i), told.join(" ").replace(/\n/g, " ").slice(0, 160));
        await tess.context().setOffline(false);
        await tess.waitForTimeout(4000);
        if (await tess.locator(".modal .btn-primary, .modal .btn-close").count()) await tess.locator(".modal .btn-primary, .modal .btn-close").first().tap();
        if (await tess.locator("button[name=pan_action_stop]:visible").count()) await press(tess, "pan_action_stop");
        ok(await until(async () => !(await s.read(id, ["pan_timer_running"])).pan_timer_running), "stopped after it came back");
    }],
    ["E07", "a slow network and an impatient finger: one report", async (ok) => {
        const id = await fresh("Slow");
        await sign(tess, "Ada");
        const slow = async (route) => { await new Promise((r) => setTimeout(r, 1500)); await route.continue().catch(() => {}); };
        await tess.route("**/web/dataset/**", slow);
        const button = tess.locator("button[name=pan_action_finish]");
        await button.scrollIntoViewIfNeeded();
        for (let i = 0; i < 4; i++) await button.tap({ timeout: 800, force: true }).catch(() => {});
        await until(async () => (await s.read(id, ["is_closed"])).is_closed, 40000);
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        await tess.unroute("**/web/dataset/**", slow);
        ok((await reports(id)) === 1, `${await reports(id)} report(s)`);
    }],
    ["E08", "the office cancels while the technician works", async (ok) => {
        const id = await fresh("Cancelled");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await admin.rpc("fsm.order", "action_cancel", [[id]]);
        await press(tess, "pan_action_stop");
        const text = await tess.locator(".o_notification").first().innerText();
        ok(text.includes("was closed"), text.replace(/\n/g, " "));
        await tess.waitForSelector("button[name=pan_action_stop]", { state: "detached" });
        ok(true, "and Stop is gone");
        const told = await admin.rpc("mail.message", "search_count", [[["res_id", "=", id], ["model", "=", "fsm.order"], ["message_type", "=", "user_notification"], ["body", "ilike", "clock on it stopped"]]]);
        ok(told === 1, "and got a message");
    }],
    ["E09", "a clock that ran all night asks when the work ended", async (ok) => {
        if (!process.env.ODOO_PSQL) return ok(false, "needs ODOO_PSQL");
        const id = await fresh("Night");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        execSync(`${process.env.ODOO_PSQL} "update pan_fsm_clock set started_at = started_at - interval '16 hours' where order_id=${id}"`);
        await press(tess, "pan_action_stop");
        await dialog(tess);
        await tess.locator(".modal button[name=action_confirm]:visible").tap();
        await tess.waitForTimeout(800);
        ok(await tess.locator(".modal div[name=stopped_at].o_field_invalid").count(), "empty is not accepted");
        ok(!(await tess.evaluate(() => document.querySelector(".modal-content").scrollWidth > innerWidth)), "fits the phone");
        await tess.keyboard.press("Escape");
        ok((await s.read(id, ["pan_timer_running"])).pan_timer_running, "Esc leaves the clock running");
        await tess.waitForSelector(".modal", { state: "detached" });
        await press(tess, "pan_action_stop");
        await dialog(tess);
        const stop = new Date(Date.now() - 13 * 3600e3);
        const local = await tess.evaluate((ms) => new Intl.DateTimeFormat("en-US", { timeZone: "Europe/Amsterdam", month: "2-digit", day: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true }).format(ms), +stop);
        await tess.locator(".modal div[name=stopped_at] input, .modal div[name=stopped_at] button").first().tap();
        await tess.locator(".modal div[name=stopped_at] input").fill(local.replace(",", ""));
        await tess.keyboard.press("Tab");
        await tess.locator(".modal .modal-title").tap().catch(() => {});
        await tess.locator(".modal button[name=action_confirm]:visible").tap();
        await until(async () => !(await s.read(id, ["pan_timer_running"])).pan_timer_running);
        const hours = (await s.read(id, ["pan_duration"])).pan_duration;
        ok(Math.abs(hours - 3) < 0.1, `${hours} hours`);
    }],
    ["E10", "nobody home: finish without a signature, and say why", async (ok) => {
        const id = await fresh("Unsigned");
        await press(tess, "pan_action_finish");
        const text = await dialog(tess);
        ok(text.includes("sign"), "Finish asks for a signature");
        await tess.locator(".modal .btn-primary").first().tap();
        await tess.waitForSelector(".modal", { state: "detached" });
        await press(tess, "pan_action_finish_unsigned");
        await dialog(tess);
        await tess.keyboard.press("Escape");
        await tess.waitForSelector(".modal", { state: "detached" });
        ok(!(await s.read(id, ["is_closed"])).is_closed, "Esc changes nothing");
        await press(tess, "pan_action_finish_unsigned");
        await dialog(tess);
        await tess.locator(".modal div[name=reason] input").fill("Key under the mat");
        await tess.locator(".modal button[name=action_confirm]:visible").tap();
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        const r = await s.read(id, ["is_closed", "pan_unsigned_reason"]);
        ok(r.is_closed && r.pan_unsigned_reason === "Key under the mat", JSON.stringify(r));
    }],
    ["E11", "a broken and an empty photo are refused and the order goes on", async (ok) => {
        const id = await fresh("Broken photo");
        for (const [name, buffer] of [["broken.png", Buffer.from("this is no picture")], ["empty.png", Buffer.alloc(0)]]) {
            await tess.locator("div[name=pan_photo_ids]").getByText("Add Photos").tap();
            await tess.waitForSelector(".modal");
            await tess.locator(".modal input[type=file]").setInputFiles({ name, mimeType: "image/png", buffer });
            await tess.waitForTimeout(800);
            await tess.locator(".modal").last().getByText("Save & Close").tap();
            await tess.waitForTimeout(800);
            await tess.locator(".o_form_button_save").tap({ timeout: 2000 }).catch(() => {});
            await tess.waitForTimeout(1500);
            const told = (await tess.locator(".o_notification, .modal").allInnerTexts()).join(" ").replace(/\n/g, " ");
            const count = (await s.read(id, ["pan_photo_count"])).pan_photo_count;
            ok(count === 0 && told, `${name}: ${count} photos, told: ${told.slice(0, 160)}`);
            await openOrder(tess, id);
            if (await tess.locator(".modal").count()) await tess.keyboard.press("Escape");
        }
    }],
    ["E12", "emoji, right to left, HTML and 500 characters in the note and the name", async (ok) => {
        const text = "🔧 שלום <b>bold</b> <script>alert(1)</script> " + "x".repeat(500);
        const id = await fresh("Text");
        await note(tess, text);
        await sign(tess, "Åda 👩‍🔧 <i>Lovelace</i>");
        await press(tess, "pan_action_finish");
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        const r = await s.read(id, ["resolution", "signed_by", "is_closed"]);
        ok(r.is_closed && r.resolution.includes("&lt;script&gt;") && r.resolution.includes("שלום") && r.signed_by.includes("👩‍🔧"), r.signed_by);
        const pdf = await admin.context().request.get(`${L.U}/report/html/pan_field_service.report_work_order/${id}`);
        ok(!(await pdf.text()).includes("<script>alert(1)"), "the report shows it as text");
    }],
    ["E13", "refresh with a half typed note keeps it", async (ok) => {
        const id = await fresh("Refresh");
        await note(tess, "Half a sent");
        await tess.waitForTimeout(300);
        await tess.reload();
        await tess.waitForSelector(".o_form_view h1");
        const kept = (await s.read(id, ["resolution"])).resolution || "";
        ok(kept.includes("Half a sent"), kept);
    }],
    ["E14", "somebody else's order is out of reach, by link too", async (ok) => {
        const id = await s.order({ person_id: s.otto, pan_title: `Otto's ${L.RUN}` });
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
        await tess.waitForTimeout(2500);
        const text = await tess.locator("body").innerText();
        const refused = await tess.rpc("fsm.order", "read", [[id], ["name"]]).then(() => false, () => true);
        ok(refused && !text.includes(`Otto's ${L.RUN}`));
    }],
    ["E15", "a colleague is working: see who, and start a clock of your own", async (ok) => {
        const otto = await L.login("otto", { phone: true });
        await stopAll();
        const id = await s.order({ person_ids: [[4, s.otto]], pan_title: `Together ${L.RUN}` });
        await otto.rpc("fsm.order", "pan_action_start", [[id]]);
        await openOrder(tess, id);
        ok((await tess.locator("div[name=pan_working_names]").innerText()).includes("Otto Other"), "sees Otto");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await press(tess, "pan_action_stop");
        await tess.waitForSelector("button[name=pan_action_start]:visible");
        ok((await s.read(id, ["pan_timer_running"])).pan_timer_running, "Otto's goes on");
        await otto.context().close();
    }],
    ["E16", "nothing sticks out at 390 pixels", async (ok) => {
        const id = await fresh("A subject that goes on and on ".repeat(8), { description: "<p>" + "word ".repeat(80) + "</p>" });
        const wide = () => tess.evaluate(() => [...document.querySelectorAll(".o_content, .o_form_sheet, .o_kanban_renderer")].some((e) => e.scrollWidth > e.clientWidth + 1));
        ok(!(await wide()), "order");
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_today_window`);
        await tess.waitForSelector(".o_kanban_record");
        ok(!(await wide()), "list");
        await admin.rpc("fsm.order", "action_cancel", [[id]]);
    }],
    ["E17", "a customer without an address or phone: no dead links", async (ok) => {
        const [p] = await admin.rpc("res.partner", "create", [[{ name: `Nowhere ${L.RUN}` }]]);
        const [loc] = await admin.rpc("fsm.location", "create", [[{ partner_id: p, owner_id: p }]]);
        await fresh("No address", { location_id: loc });
        ok(!(await tess.getByText("Open the route").count()) && !(await tess.locator("a[href^='tel:']").count()));
    }],
    ["E18", "a link in a message opens the phone screen", async (ok) => {
        const id = await fresh("Link");
        await tess.goto(`${L.U}/mail/view?model=fsm.order&res_id=${id}`);
        await tess.waitForSelector(".o_form_view h1");
        ok(await tess.locator("button[name=pan_action_start]").count(), "Start is there");
    }],
    ["E20", "after the signature nothing is typed any more, until it is removed", async (ok) => {
        const id = await fresh("Again");
        await note(tess, "First");
        await sign(tess, "Ada");
        await tess.locator(".o_form_button_save").tap().catch(() => {});
        await tess.waitForSelector("button[name=pan_action_remove_signature]:visible");
        ok(!(await tess.locator("div[name=resolution] .odoo-editor-editable").count()) && !(await tess.getByText("Add Photos").count()) &&
            !(await tess.locator("button[name=pan_action_start]:visible").count()), "nothing to type in");
        await press(tess, "pan_action_remove_signature");
        await tess.waitForSelector("div[name=resolution] .odoo-editor-editable");
        const r = await s.read(id, ["signature", "signed_by"]);
        ok(!r.signature && !r.signed_by, "removed");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await sign(tess, "Ada Again");
        await press(tess, "pan_action_finish");
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        ok((await s.read(id, ["signed_by"])).signed_by === "Ada Again", "signed again and finished");
    }],
    ["E21", "can't do: says why, and the order is with the planner", async (ok) => {
        const id = await fresh("Part missing");
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_stop]:visible");
        await press(tess, "pan_action_cant_do");
        await dialog(tess);
        await tess.locator(".modal div[name=reason] input").fill("No pump in the van");
        await tess.locator(".modal button[name=action_confirm]:visible").tap();
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        const r = await s.read(id, ["stage_id", "person_id", "pan_timer_running"]);
        ok(r.stage_id[1] === "New" && !r.person_id && !r.pan_timer_running, JSON.stringify(r));
        ok(!(await tess.locator(".o_kanban_record", { hasText: `Part missing ${L.RUN}` }).count()), "off the list");
    }],
    ["E22", "the customer signs for the time: Sign stops the clock and shows it", async (ok) => {
        if (!process.env.ODOO_PSQL) return ok(false, "needs ODOO_PSQL");
        const id = await fresh("Time");
        const back = async (hours) => {
            await press(tess, "pan_action_start");
            await tess.waitForSelector("button[name=pan_action_stop]:visible");
            execSync(`${process.env.ODOO_PSQL} "update pan_fsm_clock set started_at = started_at - interval '${hours} hours' where order_id=${id}"`);
        };
        await back(2);
        ok(!(await tess.locator("div[name=signature]:visible").count()), "nothing to sign while the clock runs");
        await press(tess, "pan_action_sign");
        await tess.waitForSelector("div[name=signature]:visible");
        const shown = await tess.locator("div[name=pan_duration]").last().innerText();
        ok(shown.trim() === "02:00", `shows ${shown}`);
        await back(16);
        await press(tess, "pan_action_sign");
        const text = await dialog(tess);
        ok(text.includes("When did you stop?"), "a forgotten clock is asked about first");
        await tess.keyboard.press("Escape");
        await tess.waitForSelector(".modal", { state: "detached" });
        ok((await s.read(id, ["pan_timer_running"])).pan_timer_running, "Esc leaves it running");
        await stopAll();
    }],
    ["E23", "the bin in the chatter does not take the report of a signed order", async (ok) => {
        const id = await fresh("Report");
        await sign(tess, "Ada");
        await press(tess, "pan_action_finish");
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 30000 });
        const [m] = await admin.rpc("mail.message", "search_read", [[["model", "=", "fsm.order"], ["res_id", "=", id], ["attachment_ids", "!=", false]], ["attachment_ids"]]);
        const r = await (await tess.context().request.post(`${L.U}/mail/attachment/delete`, { data: { jsonrpc: "2.0", method: "call", params: { attachment_id: m.attachment_ids[0] } } })).json();
        const there = await admin.rpc("ir.attachment", "search_count", [[["id", "=", m.attachment_ids[0]]]]);
        ok(there === 1 && r.error?.data?.message.includes("customer signed"), r.error?.data?.message);
    }],
    ["E24", "work without a time: on My work today, last, under Not planned", async (ok) => {
        await stopAll();
        const planned = await s.order({ pan_title: `Planned ${L.RUN}` });
        const loose = await s.order({ pan_title: `Loose ${L.RUN}`, scheduled_date_start: false });
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_today_window`);
        await tess.waitForSelector(".o_kanban_record");
        const text = await tess.locator(".o_kanban_renderer").innerText();
        const at = [`Planned ${L.RUN}`, "Not planned", `Loose ${L.RUN}`].map((t) => text.indexOf(t));
        ok(at[0] >= 0 && at[0] < at[1] && at[1] < at[2], at.join(" "));
        ok((await tess.locator(".o_pan_not_planned").count()) === 1, "one heading");
        for (const id of [planned, loose]) await admin.rpc("fsm.order", "action_cancel", [[id]]);
    }],
    ["E25", "Field Service is the one icon of ours, and opens on My work today", async (ok) => {
        const desk = await L.login("tess");
        await desk.click(".o_navbar_apps_menu button");
        const apps = await desk.locator(".o_app").allInnerTexts();
        ok(apps.includes("Field Service") && !apps.includes("My Work"), apps.join(", "));
        await desk.locator(".o_app", { hasText: "Field Service" }).click();
        await desk.waitForSelector(".o_pan_fsm_today");
        await desk.waitForSelector(".o_menu_sections button, .o_menu_sections a");
        ok((await desk.locator(".o_menu_sections button, .o_menu_sections a").count()) === 1, "with only their own work in the menu");
        await desk.context().close();
    }],
    ["E26", "Start and Stop arrive, the answer does not: pressed again the screen is right", async (ok) => {
        const id = await fresh("Lost clock");
        await loseAnswer(tess, "**/call_button/**/pan_action_start", () => press(tess, "pan_action_start"));
        await press(tess, "pan_action_start");
        ok(await tess.waitForSelector("button[name=pan_action_stop]:visible", { timeout: 8000 }).then(() => true, () => false), "Stop is there");
        await loseAnswer(tess, "**/call_button/**/pan_action_stop", () => press(tess, "pan_action_stop"));
        await press(tess, "pan_action_stop");
        ok(await tess.waitForSelector("button[name=pan_action_start]:visible", { timeout: 8000 }).then(() => true, () => false), "Start is there");
        ok(!(await s.read(id, ["pan_timer_running"])).pan_timer_running, "and the clock stands still");
    }],
    ["E27", "saved, signed and finished, each with its answer lost: everything once", async (ok) => {
        await admin.rpc("product.product", "create", [[{ name: `Seal ${L.RUN}`, type: "consu", list_price: 5 }]]);
        const id = await fresh("Lost answers");
        await photo(tess, "Before");
        await material(tess, `Seal ${L.RUN}`);
        await loseAnswer(tess, "**/web_save", () => tess.locator(".o_form_button_save").tap());
        await tess.locator(".o_form_button_save").tap();
        await tess.waitForTimeout(1500);
        let r = await s.read(id, ["pan_material_ids", "pan_photo_count"]);
        ok(r.pan_material_ids.length === 1 && r.pan_photo_count === 1, JSON.stringify(r));
        await note(tess, "New seal");
        await sign(tess, "Ada");
        await loseAnswer(tess, "**/web_save", () => press(tess, "pan_action_finish"));
        await loseAnswer(tess, "**/call_button/**/pan_action_finish", () => press(tess, "pan_action_finish"));
        await press(tess, "pan_action_finish");
        ok(await tess.waitForSelector(".o_pan_fsm_today", { timeout: 15000 }).then(() => true, () => false), "back on the list");
        r = await s.read(id, ["is_closed", "signed_by", "pan_material_ids"]);
        ok(r.is_closed && r.signed_by === "Ada" && r.pan_material_ids.length === 1 && (await reports(id)) === 1, JSON.stringify(r));
    }],
    ["E28", "the browser is closed while the camera is open: the note is there", async (ok) => {
        const id = await fresh("Camera");
        await note(tess, "Typed before the photo");
        await tess.locator("div[name=pan_photo_ids]").getByText("Add Photos").tap();
        await tess.waitForSelector(".modal");
        ok(((await s.read(id, ["resolution"])).resolution || "").includes("Typed before"), "saved");
        await tess.keyboard.press("Escape");
        await tess.waitForSelector(".modal", { state: "detached" });
        await note(tess, " and after");
        await tess.context().setOffline(true);
        await tess.locator("div[name=pan_photo_ids]").getByText("Add Photos").tap();
        await tess.waitForTimeout(2500);
        await tess.context().setOffline(false);
        await tess.waitForTimeout(5000);
        await tess.keyboard.press("Escape");
        await tess.locator(".o_form_button_save").tap();
        ok(await until(async () => (await s.read(id, ["resolution"])).resolution.includes("and after")), "without a connection the note waits on the screen");
    }],
    ["E29", "a number of a material changed, and straight on with the note", async (ok) => {
        await admin.rpc("product.product", "create", [[{ name: `Hose ${L.RUN}`, type: "consu", list_price: 5 }]]);
        const id = await fresh("Typing on");
        await material(tess, `Hose ${L.RUN}`);
        await tess.locator(".o_form_button_save").tap();
        await until(async () => (await s.read(id, ["pan_material_ids"])).pan_material_ids.length);
        await tess.locator("div[name=pan_material_ids] td[name=quantity]").first().tap();
        await tess.locator("div[name=pan_material_ids] div[name=quantity] input").fill("3");
        await note(tess, "Replaced the hose");
        await tess.waitForTimeout(500);
        await tess.keyboard.type(" and tested it");
        await tess.locator(".o_form_button_save").tap();
        ok(await until(async () => ((await s.read(id, ["resolution"])).resolution || "").includes("Replaced the hose and tested it")), "every letter");
        const [line] = await admin.rpc("pan.fsm.material", "search_read", [[["order_id", "=", id]], ["quantity"]]);
        ok(line.quantity === 3, `quantity ${line.quantity}`);
    }],
    ["E30", "an impatient second tap where Start was does not stop the clock", async (ok) => {
        const id = await fresh("Twice");
        const box = await tess.locator("button[name=pan_action_start]").boundingBox();
        const at = [box.x + box.width / 2, box.y + box.height / 2];
        await tess.touchscreen.tap(...at);
        for (let i = 0; i < 12; i++) {
            await tess.waitForTimeout(100);
            if (await tess.locator("button[name=pan_action_stop]:visible").count()) break;
        }
        await tess.touchscreen.tap(...at);
        await tess.waitForTimeout(1500);
        ok((await s.read(id, ["pan_timer_running"])).pan_timer_running, "the clock runs");
        await press(tess, "pan_action_stop");
        ok(await until(async () => !(await s.read(id, ["pan_timer_running"])).pan_timer_running), "and Stop works after that");
    }],
    ["E19", "no script errors on the way", async (ok) => ok(!tess.errors.length, tess.errors.join(" "))],
]);
