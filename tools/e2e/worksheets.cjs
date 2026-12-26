// Worksheets on a phone and in the office. ODOO_URL; needs pan_field_service_worksheet.
// SHOTS=directory: pictures for docs/screenshots.
const L = require("./lib.cjs");
let admin, s, tess, otto, template;

const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 200)))
        if (await fn()) return true;
    return false;
};
const shot = async (page, name, options = {}) => {
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, ...options });
};
const openOrder = async (page, id) => {
    await page.goto(`${L.U}/odoo/action-pan_field_service.action_my_work/${id}`);
    await page.waitForSelector(".o_form_view h1");
};
const fresh = async (vals = {}) => {
    const id = await s.order({ pan_title: "Boiler maintenance", ...vals });
    await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: template }]]);
    await openOrder(tess, id);
    return id;
};
const question = (page, name) => page.locator(`.o_pan_answer[data-question="${name}"]`);
const answers = async (id) => {
    const rows = await admin.rpc("pan.fsm.worksheet.answer", "search_read", [
        [["order_id", "=", id]], ["name", "answer", "write_date"],
    ]);
    return Object.fromEntries(rows.map((r) => [r.name, r.answer]));
};
const save = async (page) => {
    await page.locator(".o_form_button_save:visible").first().tap();
    await page.waitForSelector(".o_form_button_save:visible", { state: "detached", timeout: 15000 }).catch(() => {});
};
const dialogs = (page) => page.locator(".modal").count();
const press = async (page, name) => {
    const button = page.locator(`button[name=${name}]:visible`);
    await button.scrollIntoViewIfNeeded();
    await button.tap();
};
const draw = async (page) => {
    await page.waitForSelector(".modal canvas");
    await page.waitForTimeout(800);
    await page.locator(".modal footer .btn-primary").tap();
    await page.waitForSelector(".modal", { state: "detached" });
};
const quick = async (page) => {
    await question(page, "Valve closed").getByText("Yes", { exact: true }).tap();
    await question(page, "Pressure").locator("input").fill("2.1");
};
const photo = (page, name, buffer = L.PNG) =>
    question(page, name).locator("input[type=file]").setInputFiles({ name: "p.png", mimeType: "image/png", buffer });
// As large as a phone makes them.
const picture = async (page) => {
    const data = await page.evaluate(() => {
        const canvas = Object.assign(document.createElement("canvas"), { width: 4000, height: 3000 });
        const c = canvas.getContext("2d");
        const box = (color, ...at) => ((c.fillStyle = color), c.fillRect(...at));
        box("#d8d4cc", 0, 0, 4000, 3000);
        box("#f4f4f2", 900, 300, 2200, 2000);
        box("#3b4a54", 1250, 1500, 1500, 400);
        box("#b8763a", 1300, 2300, 120, 700);
        box("#b8763a", 2500, 2300, 120, 700);
        c.fillStyle = "#e8702a";
        for (let x = 1400; x < 2700; x += 200) c.beginPath(), c.ellipse(x, 1720, 60, 130, 0, 0, 7), c.fill();
        return canvas.toDataURL().split(",")[1];
    });
    return Buffer.from(data, "base64");
};

L.run([
    ["W01", "a manager makes a template on the form", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        tess = await L.login("tess", { phone: true });
        const q = (name, question_type, more = {}) => [0, 0, { name, question_type, ...more }];
        [template] = await admin.rpc("pan.fsm.worksheet.template", "create", [[{
            name: "Boiler maintenance",
            question_ids: [
                q("Before you start", "heading"),
                q("Valve closed", "check", { required: true, help: "Turn it to the right" }),
                q("Serial number", "text"),
                q("Measurements", "heading"),
                q("Pressure", "number", { required: true, unit: "bar", has_lowest: true, lowest: 1.5, has_highest: true, highest: 2.5 }),
                q("Outside temperature", "number", { unit: "°C" }),
                q("Condition", "choice", { option_ids: ["Good", "Worn", "Replace"].map((name) => [0, 0, { name }]) }),
                q("Next visit", "date"),
                q("Photo of the burner", "photo"),
                q("Remarks", "long_text"),
                q("Tenant", "signature"),
            ].map((line, i) => (line[2].sequence = i, line)),
        }]]);
        await admin.open("action-pan_field_service_worksheet.action_worksheet_template/new");
        await admin.locator("div[name=name] input, div[name=name] textarea").first().fill(`Boiler ${L.RUN}`);
        const add = async (name, type, more = async () => {}) => {
            await admin.locator("div[name=question_ids] .o_field_x2many_list_row_add a").click();
            const box = admin.locator(".modal");
            await box.locator("div[name=name] input, div[name=name] textarea").first().fill(name);
            await box.locator("div[name=question_type] select, div[name=question_type] input").first().click();
            await admin.locator(".o_select_menu_item", { hasText: new RegExp(`^${type}$`) }).click();
            await more(box);
            await box.getByText("Save & Close").click();
            await box.waitFor({ state: "detached" });
        };
        await add("Pressure", "Number", async (box) => {
            await box.locator("div[name=unit] input").fill("bar");
            await box.locator("div[name=has_highest] input").check();
            await box.locator("div[name=highest] input").fill("2.5");
        });
        await add("Condition", "Choice", async (box) => {
            for (const name of ["Good", "Bad"]) {
                await box.locator("div[name=option_ids] .o_field_x2many_list_row_add a").click();
                await box.locator("div[name=option_ids] .o_selected_row input").last().fill(name);
            }
        });
        await admin.locator(".o_form_button_save").click();
        const made = async () => admin.rpc("pan.fsm.worksheet.template", "search_read", [[["name", "=", `Boiler ${L.RUN}`]], ["question_ids"]]);
        await until(async () => (await made()).length);
        const rows = await admin.rpc("pan.fsm.worksheet.question", "read", [(await made())[0]?.question_ids || [], ["name", "details"]]);
        ok(JSON.stringify(rows.map((r) => [r.name, r.details])) === '[["Pressure","At most 2.5 bar"],["Condition","Good, Bad"]]', JSON.stringify(rows));
        await admin.open(`action-pan_field_service_worksheet.action_worksheet_template/${template}`);
        await admin.waitForSelector("div[name=question_ids] .o_data_row");
        await shot(admin, "desktop-worksheet-template");
    }],
    ["W02", "nine answers on the phone, one dialog: to draw the signature", async (ok) => {
        const id = await fresh();
        await tess.locator(".o_pan_worksheet").scrollIntoViewIfNeeded();
        await shot(tess, "phone-worksheet-empty");
        const start = Date.now();
        await question(tess, "Valve closed").getByText("Yes", { exact: true }).tap();
        await question(tess, "Serial number").locator("input").fill("SN 1234");
        const pressure = question(tess, "Pressure").locator("input");
        ok((await pressure.getAttribute("inputmode")) === "decimal", "keyboard with numbers");
        await pressure.fill("2,75");
        ok(await until(() => question(tess, "Pressure").getByText("Out of range").isVisible(), 2000), "marked while typing");
        await question(tess, "Outside temperature").locator("input").fill("-3.5");
        await question(tess, "Condition").getByText("Worn").tap();
        await question(tess, "Next visit").locator("input").fill("2027-12-10");
        await photo(tess, "Photo of the burner", await picture(tess));
        await question(tess, "Photo of the burner").locator("img").waitFor();
        await question(tess, "Remarks").locator("textarea").fill("Burner cleaned.\nSmall leak.");
        ok(!(await dialogs(tess)), "no dialog so far");
        await question(tess, "Tenant").locator("input").fill("Tom Tenant");
        await question(tess, "Tenant").locator(".o_signature").tap();
        await draw(tess);
        ok(await until(async () => (await tess.locator(".o_pan_progress").innerText()) === "9/9"), "9/9");
        if (await tess.locator(".o_form_button_save:visible").count()) await save(tess);
        const done = await answers(id);
        const want = { "Valve closed": "Yes", "Serial number": "SN 1234", Pressure: "2.75 bar", "Outside temperature": "-3.5 °C", Condition: "Worn", "Next visit": "12/10/2027", "Photo of the burner": "Photo", Remarks: "Burner cleaned.\nSmall leak.", Tenant: "Signed by Tom Tenant" };
        ok(Object.entries(want).every(([k, v]) => done[k] === v), `${Math.round((Date.now() - start) / 1000)} s ${JSON.stringify(done)}`);
        await openOrder(tess, id);
        const [kept] = await admin.rpc("ir.attachment", "search_read", [[["res_model", "=", "pan.fsm.worksheet.answer"], ["res_field", "=", "photo"]], ["file_size", "mimetype"]], { order: "id desc", limit: 1 });
        ok(kept.mimetype === "image/jpeg" && kept.file_size < 500000, `made smaller: ${JSON.stringify(kept)}`);
        await question(tess, "Pressure").scrollIntoViewIfNeeded();
        await tess.waitForTimeout(500);
        await shot(tess, "phone-worksheet");
        if (process.env.SHOTS) {
            const pdf = await admin.context().request.get(`${L.U}/report/pdf/pan_field_service.report_work_order/${id}`);
            require("fs").writeFileSync(`${process.env.SHOTS}/worksheet-report.pdf`, await pdf.body());
            const wide = await L.login("tess"), narrow = await L.login("admin", { phone: true });
            await openOrder(wide, id);
            await wide.locator(".o_pan_worksheet").scrollIntoViewIfNeeded();
            await question(wide, "Pressure").scrollIntoViewIfNeeded();
            await shot(wide, "desktop-worksheet-technician");
            await narrow.open(`action-pan_field_service_worksheet.action_worksheet_template/${template}`);
            await narrow.waitForSelector("div[name=question_ids] .o_data_row, div[name=question_ids] .o_kanban_record");
            await shot(narrow, "phone-worksheet-template");
            for (const [page, name] of [[wide, "desktop"], [narrow, "phone"]]) {
                await page.goto(`${L.U}/report/html/pan_field_service.report_work_order/${id}`);
                await page.waitForLoadState("networkidle");
                await shot(page, `${name}-worksheet-report`, { fullPage: true });
            }
        }
        ok((await pressure.inputValue()) === "2.75", "read back");
    }],
    ["W03", "fits 390 wide, and a finger", async (ok) => {
        await fresh();
        const wide = await tess.evaluate(() => [document.documentElement.scrollWidth, document.querySelector(".o_content").scrollWidth]);
        ok(Math.max(...wide) <= 390, `width ${wide}`);
        const small = await tess.locator(".o_pan_answer button, .o_pan_answer input:not([type=file]), .o_pan_answer textarea").evaluateAll(
            (all) => all.map((el) => el.getBoundingClientRect().height).filter((h) => h && h < 40));
        ok(!small.length, `lower than 40 px: ${small}`);
    }],
    ["W04", "the phone closes the page: nothing typed is lost", async (ok) => {
        const id = await fresh();
        await question(tess, "Serial number").locator("input").fill("SN 77");
        await question(tess, "Remarks").locator("textarea").pressSequentially("Half a sen");
        await tess.goto("about:blank");
        const kept = await until(async () => (await answers(id)).Remarks === "Half a sen");
        ok(kept && (await answers(id))["Serial number"] === "SN 77", JSON.stringify(await answers(id)));
    }],
    ["W05", "saved before the camera opens", async (ok) => {
        const id = await fresh();
        await question(tess, "Serial number").locator("input").fill("SN 88");
        const chooser = tess.waitForEvent("filechooser");
        await question(tess, "Photo of the burner").locator("button").first().tap();
        await chooser;
        ok(await until(async () => (await answers(id))["Serial number"] === "SN 88"));
    }],
    ["W06", "typed while a slow save is on its way", async (ok) => {
        const id = await fresh();
        const slow = async (route) => {
            await new Promise((r) => setTimeout(r, 1500));
            await route.continue().catch(() => {});
        };
        await tess.route("**/web_save", slow);
        await question(tess, "Valve closed").getByText("No", { exact: true }).tap();
        await tess.locator(".o_form_button_save:visible").first().tap();
        await tess.waitForTimeout(200);
        const remarks = question(tess, "Remarks").locator("textarea");
        await remarks.pressSequentially("Typed while it was saving", { delay: 90 });
        await question(tess, "Condition").getByText("Good").tap();
        ok((await remarks.inputValue()) === "Typed while it was saving", "stays on the screen");
        await tess.waitForTimeout(2500);
        await tess.unroute("**/web_save", slow);
        ok((await remarks.inputValue()) === "Typed while it was saving", "also after the save");
        if (await tess.locator(".o_form_button_save:visible").count()) await save(tess);
        const done = await answers(id);
        ok(done.Remarks === "Typed while it was saving" && done.Condition === "Good" && done["Valve closed"] === "No", JSON.stringify(done));
    }],
    ["W07", "the answer of the server gets lost, and it is sent again", async (ok) => {
        const id = await fresh();
        await quick(tess);
        let lost = 0;
        const drop = async (route) => {
            if (lost++) return route.continue().catch(() => {});
            await route.fetch().catch(() => {});
            await route.abort("connectionreset").catch(() => {});
        };
        await tess.route("**/web_save", drop);
        await photo(tess, "Photo of the burner");
        await until(() => lost);
        await tess.waitForTimeout(4500);
        await tess.unroute("**/web_save", drop);
        ok(await question(tess, "Photo of the burner").locator("img").isVisible(), "still on the screen");
        if (await tess.locator(".o_form_button_save:visible").count()) await save(tess);
        const done = await answers(id);
        ok(done["Photo of the burner"] === "Photo" && done.Pressure === "2.1 bar", JSON.stringify(done));
        await openOrder(tess, id);
        ok((await tess.locator(".o_pan_progress").innerText()) === "3/9", "3/9");
    }],
    ["W08", "no connection at all, and then it is back", async (ok) => {
        const id = await fresh();
        await tess.context().setOffline(true);
        await quick(tess);
        // Odoo says it on top of its own Save button.
        await tess.locator(".o_notification_close").first().tap({ timeout: 5000 }).catch(() => {});
        await tess.locator(".o_form_button_save:visible").first().tap({ timeout: 5000 });
        await tess.waitForTimeout(1500);
        ok((await question(tess, "Pressure").locator("input").inputValue()) === "2.1", "still there");
        await tess.context().setOffline(false);
        await tess.locator(".o_notification", { hasText: "back online" }).waitFor();
        await tess.locator(".o_notification", { hasText: "back online" }).waitFor({ state: "detached" });
        await save(tess);
        ok((await answers(id)).Pressure === "2.1 bar");
    }],
    ["W09", "no Sign without what is required, and what is signed is locked", async (ok) => {
        const id = await fresh();
        await press(tess, "pan_action_sign");
        await tess.waitForSelector(".modal .modal-body");
        const said = await tess.locator(".modal").innerText();
        ok(said.includes("Boiler maintenance: Valve closed, Pressure"), said.replace(/\s+/g, " "));
        await shot(tess, "phone-worksheet-required");
        await tess.locator(".modal .btn-primary").tap();
        await tess.waitForSelector(".modal", { state: "detached" });
        await quick(tess);
        // On a slow connection the place to sign is there before the press is answered.
        const slow = async (route) => {
            await new Promise((r) => setTimeout(r, 1500));
            await route.continue().catch(() => {});
        };
        await tess.route("**/call_button/**", slow);
        await press(tess, "pan_action_sign");
        await tess.waitForSelector("div[name=signature]:visible");
        await tess.locator("div[name=signed_by] input").fill("Ada");
        await tess.waitForTimeout(2500);
        await tess.unroute("**/call_button/**", slow);
        ok((await tess.locator("div[name=signed_by] input").inputValue()) === "Ada", "the name stays");
        await tess.locator("div[name=signature] .o_signature").first().tap();
        await draw(tess);
        await save(tess);
        ok(await until(async () => !(await tess.locator(".o_pan_answer input").count())), "to read only");
        await press(tess, "pan_action_finish");
        const closed = await until(async () => (await s.read(id, ["is_closed"])).is_closed);
        ok(closed, closed ? "finished" : (await tess.locator(".modal, .o_notification").allInnerTexts()).join(" ").replace(/\s+/g, " "));
        if (!closed) await shot(tess, "failed-finish");
    }],
    ["W10", "a technician adds a worksheet and removes it", async (ok) => {
        const id = await s.order({ pan_title: "Second boiler" });
        await openOrder(tess, id);
        await press(tess, "pan_action_add_worksheet");
        await tess.locator(".modal").getByText("Boiler maintenance", { exact: true }).first().tap();
        await tess.locator(".modal button[name=action_add]").tap();
        await question(tess, "Pressure").waitFor();
        ok(true, "added");
        await tess.locator(".o_pan_worksheet").getByText("Remove", { exact: true }).tap();
        await tess.locator(".modal footer .btn-primary").tap();
        await tess.waitForSelector(".o_pan_worksheet", { state: "detached" });
        ok(!(await admin.rpc("pan.fsm.worksheet", "search_count", [[["order_id", "=", id]]])), "gone");
    }],
    ["W11", "two technicians on one worksheet", async (ok) => {
        otto = await L.login("otto", { phone: true });
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await openOrder(otto, id);
        await question(tess, "Serial number").locator("input").fill("From Tess");
        await question(otto, "Remarks").locator("textarea").fill("From Otto");
        await Promise.all([save(tess), save(otto)]);
        await until(async () => (await answers(id)).Remarks && (await answers(id))["Serial number"]);
        const done = await answers(id);
        ok(done["Serial number"] === "From Tess" && done.Remarks === "From Otto", JSON.stringify(done));
    }],
    ["W12", "no number is not saved as one", async (ok) => {
        const id = await fresh();
        const pressure = question(tess, "Pressure").locator("input");
        await pressure.fill("2.1.5");
        await question(tess, "Remarks").locator("textarea").tap();
        ok((await pressure.getAttribute("class")).includes("is-invalid"), "marked");
        await tess.locator(".o_form_button_save:visible").first().tap().catch(() => {});
        await tess.waitForTimeout(1000);
        ok(!(await answers(id)).Pressure && (await pressure.inputValue()) === "2.1.5", "not saved, still there");
        await pressure.fill("0");
        await save(tess);
        ok((await answers(id)).Pressure === "0 bar", "zero is");
    }],
    ["W13", "the office puts one on and fills in", async (ok) => {
        const id = await s.order({ pan_title: "From the office" });
        const pia = await L.login("pia");
        await pia.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        await pia.locator(".nav-link", { hasText: "Worksheets" }).click();
        await pia.locator("div[name=pan_worksheet_ids] .o_field_x2many_list_row_add a").click();
        await pia.locator("div[name=pan_worksheet_ids] div[name=template_id] input").fill("Boiler main");
        await pia.locator(".o-autocomplete--dropdown-item").first().click();
        await pia.locator(".o_form_button_save").click();
        await question(pia, "Pressure").waitFor();
        await question(pia, "Pressure").locator("input").fill("1.8");
        await question(pia, "Valve closed").getByText("Yes", { exact: true }).click();
        await pia.mouse.move(0, 0);
        await pia.waitForTimeout(500);
        await shot(pia, "desktop-worksheet");
        await pia.locator(".o_form_button_save").click();
        ok(await until(async () => (await answers(id)).Pressure === "1.8 bar"));
        ok(!pia.errors.length, pia.errors.join(" | "));
    }],
    ["W14", "no error in the browser", async (ok) => {
        const errors = [...admin.errors, ...tess.errors, ...(otto?.errors || [])];
        ok(!errors.length, errors.join(" | "));
    }],
]);
