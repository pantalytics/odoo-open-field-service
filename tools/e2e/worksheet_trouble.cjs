// Worksheets when something goes wrong: a bad photo, no connection, somebody else on the
// same order. ODOO_URL; needs pan_field_service_worksheet. SHOTS=directory: pictures.
const L = require("./lib.cjs");
const W = require("./worksheet_lib.cjs");
const { until, shot, openOrder, fresh, question, answers, save, press, draw, quick, photo, notice } = W;
let admin, s, tess, otto;

const kept = (page, id) => page.evaluate((end) => Object.keys(localStorage).filter((k) => k.startsWith("pan_worksheet/") && k.endsWith(end)), `/${id}`);
const put = (user, id, name, vals) =>
    user.rpc("pan.fsm.worksheet.answer", "search", [[["order_id", "=", id], ["name", "=", name]]])
        .then((ids) => user.rpc("pan.fsm.worksheet.answer", "write", [ids, vals]));
const notes = async (id) => {
    const rows = await admin.rpc("mail.message", "search_read", [[["model", "=", "fsm.order"], ["res_id", "=", id]], ["body"]]);
    return rows.map((r) => r.body.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ")).join(" | ");
};
// What stays until they close it, and lies over Save.
const read = async (page) => {
    const box = page.locator(".o_notification_close");
    while (await box.count()) await box.first().tap({ timeout: 2000 }).catch(() => {});
};
const boxOf = (page) => page.locator(".o_pan_answer[data-question=Remarks] textarea");
const tapSave = (page) => page.locator(".o_form_button_save:visible").first().tap();
const leave = async (page, accept) => {
    const said = [];
    page.once("dialog", (d) => (said.push(d.type()), accept ? d.accept() : d.dismiss()));
    // Odoo's save of a page that goes out of sight gets past what is cut here.
    if (accept) await page.evaluate(() => Object.defineProperty(document, "visibilityState", { get: () => "visible" }));
    await page.reload({ timeout: 15000 }).catch(() => {});
    return said[0];
};
// Only the calls: the page itself loads.
const cut = async (page, on) => {
    if (on) await page.route("**/*", (route) => (route.request().method() === "POST" ? route.abort("internetdisconnected") : route.continue()));
    else {
        await page.unroute("**/*");
        // A screen that opened in between could not read: that is what was asked for here.
        page.errors = page.errors.filter((text) => !/Caused by: ConnectionLostError/.test(text));
    }
};
const sizes = (locator) => locator.evaluateAll((all) => all.map((el) => el.getBoundingClientRect()).map((r) => [r.left, r.top, r.width, r.height].map(Math.round)));

L.run([
    ["X01", "a photo that is none changes nothing", async (ok) => {
        await W.setup();
        ({ admin, s, tess } = W.w);
        otto = await L.login("otto", { phone: true });
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await photo(tess, "Photo of the burner");
        await until(async () => (await answers(id))["Photo of the burner"]); // saves itself
        await photo(tess, "Photo of the burner", Buffer.from("ftypheic, not a picture"));
        const said = await notice(tess, "no photo");
        ok(said.includes("Photo of the burner: this is no photo that can be used."), said);
        ok(await question(tess, "Photo of the burner").getByText("This photo cannot be used.").isVisible(), "also at the question");
        await quick(tess);
        await save(tess);
        const done = await answers(id);
        ok(done["Photo of the burner"] === "Photo" && done.Pressure === "2.1 bar", JSON.stringify(done));
        ok(await question(tess, "Photo of the burner").locator("img").isVisible(), "the previous photo is there");
    }],
    ["X02", "a wrong number stores nothing and Save says which", async (ok) => {
        const id = await fresh();
        await quick(tess);
        await save(tess);
        const pressure = question(tess, "Pressure").locator("input");
        for (const wrong of ["1.8.5", "1.234,5", "abc"]) {
            await pressure.fill("");
            await pressure.pressSequentially(wrong);
            await question(tess, "Serial number").locator("input").fill(`SN ${wrong}`);
            await tapSave(tess);
            const said = await notice(tess, `${wrong} is not a number`);
            const now = await answers(id);
            ok(said.includes("Pressure") && (await pressure.inputValue()) === wrong && now.Pressure === "2.1 bar" && !now["Serial number"].includes(wrong), `${said} ${now.Pressure}`);
        }
        ok((await pressure.getAttribute("class")).includes("is-invalid"), "marked");
        await shot(tess, "phone-worksheet-wrong-number");
        await pressure.fill("1.85");
        await save(tess);
        const done = await answers(id);
        ok(done.Pressure === "1.85 bar" && done["Serial number"] === "SN abc", JSON.stringify(done));
    }],
    ["X03", "the office removes the worksheet that is open", async (ok) => {
        const id = await fresh();
        await quick(tess);
        await save(tess);
        await question(tess, "Remarks").locator("textarea").fill("Small leak");
        await tess.locator("div[name=resolution] textarea, div[name=resolution] .odoo-editor-editable").first().fill("Cleaned");
        const ids = await admin.rpc("pan.fsm.worksheet", "search", [[["order_id", "=", id]]]);
        await admin.rpc("pan.fsm.worksheet", "unlink", [ids]);
        await tapSave(tess);
        const said = await notice(tess, "was changed or removed");
        ok(said.includes("Boiler maintenance was changed or removed. Not saved: Remarks: Small leak"), said);
        ok((await s.read(id, ["resolution"])).resolution.includes("Cleaned"), "what was done is saved");
        ok(await until(async () => !(await tess.locator(".o_pan_worksheet").count())), "gone from the screen");
        ok(/Pressure: 2.1 bar/.test(await notes(id)), await notes(id));
        ok(await until(async () => !(await kept(tess, id)).length), "nothing kept");
    }],
    ["X04", "two people on the same answer: nothing is lost silently", async (ok) => {
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await openOrder(otto, id);
        await boxOf(otto).fill("Gas smell in the kitchen, valve shut");
        await save(otto);
        await boxOf(tess).fill("All fine");
        await question(tess, "Serial number").locator("input").fill("SN 5");
        await tapSave(tess);
        const theirs = question(tess, "Remarks").locator(".o_pan_theirs");
        await theirs.waitFor();
        const said = (await theirs.innerText()).replace(/\s+/g, " ");
        ok(said.includes("Otto Other changed this") && said.includes("All fine"), said);
        ok((await boxOf(tess).inputValue()).startsWith("Gas smell"), "theirs is in the field");
        let now = await answers(id);
        ok(now.Remarks.startsWith("Gas smell") && now["Serial number"] === "SN 5", JSON.stringify(now));
        await theirs.scrollIntoViewIfNeeded();
        await tess.waitForTimeout(300);
        await shot(tess, "phone-worksheet-somebody-else");
        await theirs.getByText("Use mine").tap();
        ok((await boxOf(tess).inputValue()) === "All fine", "mine is back");
        await save(tess);
        now = await answers(id);
        ok(now.Remarks === "All fine", now.Remarks);
        ok(/Gas smell in the kitchen, valve shut/.test(await notes(id)), await notes(id));
        await press(tess, "pan_action_sign");
        ok(await notice(tess, "Answer these questions first").then(() => true, () => false), "after Use mine, Sign answers");
        // And the other way around: leave theirs.
        await boxOf(otto).fill("Valve is open again");
        await tapSave(otto);
        await question(otto, "Remarks").locator(".o_pan_theirs").getByText("Keep this one").tap();
        ok((await boxOf(otto).inputValue()) === "All fine" && !(await kept(otto, id)).length, "theirs stays");
        await press(otto, "pan_action_sign");
        ok(await notice(otto, "Answer these questions first").then(() => true, () => false), "after Keep this one, Sign answers");
        await quick(otto);
        await save(otto);
        await otto.locator("div[name=signed_by] input").fill("Ada");
        await otto.locator("div[name=signature] .o_signature").first().tap();
        await draw(otto);
        await press(otto, "pan_action_finish");
        ok(await until(async () => (await s.read(id, ["is_closed"])).is_closed), "and Finish finishes");
    }],
    ["X05", "leaving the order with an answer that was not taken", async (ok) => {
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window`);
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
        await tess.waitForSelector(".o_form_view h1");
        await put(otto, id, "Remarks", { value_text: "Gas smell" });
        await boxOf(tess).fill("All fine");
        await tess.locator(".o_breadcrumb a, .o_back_button, .breadcrumb-item a").first().tap();
        const theirs = question(tess, "Remarks").locator(".o_pan_theirs");
        ok(await theirs.waitFor({ timeout: 8000 }).then(() => true, () => false), "stays and shows it");
        await theirs.getByText("Keep this one").tap();
        await tess.locator(".o_breadcrumb a, .o_back_button, .breadcrumb-item a").first().tap();
        ok(await until(async () => !(await tess.locator(".o_pan_answer").count())), "and then it goes");
    }],
    ["X06", "typed without a connection, then a reload", async (ok) => {
        const id = await fresh();
        await cut(tess, true);
        await quick(tess);
        await question(tess, "Condition").getByText("Worn").tap();
        await question(tess, "Next visit").locator("input").fill("2027-12-10");
        await boxOf(tess).fill("Leaks a bit");
        await photo(tess, "Photo of the burner"); // tries to save
        await tess.waitForTimeout(1500);
        await shot(tess, "phone-worksheet-offline");
        ok((await leave(tess, false)) === "beforeunload", "asked before it goes");
        await tess.waitForTimeout(1500);
        ok((await boxOf(tess).inputValue()) === "Leaks a bit" && (await tess.locator(".o_form_button_save:visible").count()) > 0, "stayed, and still to save");
        await leave(tess, true);
        await cut(tess, false);
        await openOrder(tess, id);
        const said = await notice(tess, "put back");
        ok(said.includes("Remarks") && said.includes("Pressure"), said);
        const lost = await notice(tess, "make it again");
        ok(lost.includes("Photo of the burner"), lost);
        ok((await boxOf(tess).inputValue()) === "Leaks a bit", "back in the field");
        await shot(tess, "phone-worksheet-put-back");
        await read(tess);
        await save(tess);
        const done = await answers(id);
        ok(done.Remarks === "Leaks a bit" && done.Pressure === "2.1 bar" && done.Condition === "Worn" && done["Next visit"] === "12/10/2027" && done["Valve closed"] === "Yes", JSON.stringify(done));
        ok(!(await kept(tess, id)).length, "and forgotten");
    }],
    ["X07", "put back never over a newer answer or a signature", async (ok) => {
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await cut(tess, true);
        await boxOf(tess).fill("All fine");
        await tapSave(tess);
        await tess.waitForTimeout(1000);
        await leave(tess, true);
        await put(otto, id, "Remarks", { value_text: "Gas smell" });
        await cut(tess, false);
        await openOrder(tess, id);
        await question(tess, "Remarks").locator(".o_pan_theirs").waitFor();
        ok((await boxOf(tess).inputValue()) === "Gas smell" && (await answers(id)).Remarks === "Gas smell", "a choice, not a change");
        await put(otto, id, "Valve closed", { value_check: "yes" });
        await put(otto, id, "Pressure", { value_number: 2 });
        await otto.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Ada" }]);
        await openOrder(tess, id);
        const said = await notice(tess, "Not saved");
        ok(said.includes("Remarks: All fine") && !(await kept(tess, id)).length, said);
        ok((await answers(id)).Remarks === "Gas smell", "signed stays signed");
        // With the order open.
        const other = await fresh({ person_ids: [[4, s.otto]] });
        await put(otto, other, "Valve closed", { value_check: "yes" });
        await put(otto, other, "Pressure", { value_number: 2 });
        await tess.reload();
        await boxOf(tess).fill("Too late");
        await otto.rpc("fsm.order", "write", [[other], { signature: L.PNG.toString("base64"), signed_by: "Ada" }]);
        await tapSave(tess);
        ok((await notice(tess, "Not saved")).includes("Remarks: Too late"), "named");
        await tess.locator(".modal button.btn-primary").first().tap();
        ok(await until(async () => !(await boxOf(tess).count()) && (await tess.locator("button[name=pan_action_sign]:visible").count()) === 0), "and the signed order is on the screen");
    }],
    ["X08", "a signature without a name", async (ok) => {
        await fresh();
        await quick(tess);
        await question(tess, "Tenant").locator(".o_signature").tap();
        const canvas = await tess.waitForSelector(".modal canvas");
        await tess.waitForTimeout(800);
        const { x, y, width, height } = await canvas.boundingBox();
        await tess.mouse.move(x + 40, y + height / 2);
        await tess.mouse.down();
        await tess.mouse.move(x + width / 2, y + 20, { steps: 8 });
        await tess.mouse.up();
        await shot(tess, "x08");
        await tess.locator(".modal footer .btn-primary").tap();
        await tess.waitForSelector(".modal", { state: "detached" });
        await press(tess, "pan_action_sign");
        const said = await notice(tess, "Answer these questions first");
        ok(said.includes("Tenant"), said);
        ok(await question(tess, "Tenant").getByText("Name missing").isVisible(), "and what is missing");
    }],
    ["X09", "the office adds a worksheet while the customer signs", async (ok) => {
        const id = await fresh();
        await quick(tess);
        await press(tess, "pan_action_sign");
        await tess.waitForSelector("div[name=signature]:visible");
        await tess.locator("div[name=signed_by] input").fill("Ada");
        await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: W.w.template }]]);
        await tess.locator("div[name=signature] .o_signature").first().tap();
        await draw(tess);
        await tapSave(tess);
        const said = await notice(tess, "Let the customer sign again");
        ok(said.includes("Boiler maintenance 2"), said);
        ok(await until(async () => (await tess.locator(".o_pan_worksheet").count()) === 2), "the new one is on the screen");
        ok(await until(async () => (await tess.locator(".o_pan_missing").count()) === 2), "its questions are marked");
        const now = await s.read(id, ["signature", "signed_by"]);
        ok(!now.signature && now.signed_by === "Ada" && (await answers(id)).Pressure !== undefined, `the name is kept: ${now.signed_by}`);
        await tess.locator(".o_pan_worksheet").last().getByText("Yes", { exact: true }).tap();
        await tess.locator(".o_pan_worksheet").last().locator("[data-question=Pressure] input").fill("2");
        await press(tess, "pan_action_sign");
        await tess.waitForSelector("div[name=signature]:visible");
        ok((await tess.locator("div[name=signed_by] input").inputValue()) === "Ada", "and on the screen");
        await tess.locator("div[name=signature] .o_signature").first().tap();
        await draw(tess);
        await save(tess);
        ok(await until(async () => (await s.read(id, ["signature"])).signature), "signed");
    }],
    ["X16", "the office adds a worksheet, and then Sign", async (ok) => {
        const id = await fresh();
        const running = await admin.rpc("fsm.order", "search", [[["pan_clock_ids.user_id.login", "=", "tess"]]]);
        for (const other of running) await admin.rpc("fsm.order", "pan_action_complete", [[other]]); // one clock at a time
        await press(tess, "pan_action_start");
        await tess.waitForSelector("button[name=pan_action_start]:visible", { state: "detached" });
        await quick(tess);
        await save(tess); // nothing left to save: Sign does not read the order again
        await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: W.w.template }]]);
        await press(tess, "pan_action_sign");
        const said = await notice(tess, "Answer these questions first");
        ok(said.includes("Boiler maintenance 2: Valve closed, Pressure"), said);
        ok((await tess.locator(".o_pan_worksheet").count()) === 2 && (await tess.locator(".o_pan_missing").count()) === 2, "on the screen and marked");
        ok((await question(tess, "Pressure").first().locator("input").inputValue()) === "2.1", "what was typed stays");
        ok(!(await W.dialogs(tess)), "no dialog");
    }],
    ["X10", "read it before signing", async (ok) => {
        await fresh();
        await quick(tess);
        await press(tess, "pan_action_preview");
        const frame = tess.frameLocator("iframe");
        await frame.getByText("2.1 bar").waitFor({ timeout: 20000 });
        ok(true, "what was typed is on it");
        await shot(tess, "phone-worksheet-preview");
        await tess.locator(".o_back_button, .breadcrumb-item a, .o_breadcrumb a").first().tap();
        await tess.waitForSelector(".o_form_view h1");
        ok(await until(async () => (await question(tess, "Pressure").locator("input").inputValue()) === "2.1"), "and back");
    }],
    ["X11", "Save and Discard for a thumb, and Discard asks", async (ok) => {
        const id = await fresh();
        await quick(tess);
        await boxOf(tess).fill("Three answers");
        const [[x1, , w1, h1], [x2, , w2, h2]] = await sizes(tess.locator(".o_form_status_indicator_buttons button:visible"));
        ok(Math.min(w1, h1, w2, h2) >= 44 && x2 - x1 - w1 >= 8, `${w1}x${h1} ${w2}x${h2}, ${x2 - x1 - w1} between`);
        await shot(tess, "phone-worksheet-save");
        await tess.locator(".o_form_button_cancel:visible").tap();
        await tess.locator(".modal").getByText("Keep", { exact: true }).tap();
        ok((await boxOf(tess).inputValue()) === "Three answers", "kept");
        await tess.locator(".o_form_button_cancel:visible").tap();
        await tess.locator(".modal").locator("footer .btn-primary").tap();
        ok(await until(async () => (await boxOf(tess).inputValue()) === ""), "gone when they say so");
        ok(await until(async () => !(await kept(tess, id)).length), "also from the browser");
    }],
    ["X12", "the choices of Add a worksheet are on the screen", async (ok) => {
        await fresh();
        await press(tess, "pan_action_add_worksheet");
        const radio = tess.locator(".modal .o_radio_item input");
        await radio.first().waitFor();
        const all = await sizes(radio);
        ok(all.every(([left]) => left >= 8), JSON.stringify(all[0]));
        await shot(tess, "phone-worksheet-add");
        await tess.locator(".modal .btn-close, .modal .oi-arrow-left").first().tap().catch(() => {});
    }],
    ["X13", "a template and its types, and the orders that are planned", async (ok) => {
        const [type] = await admin.rpc("fsm.order.type", "create", [[{ name: `Type ${L.RUN}` }]]);
        const ids = [await s.order({ type }), await s.order({ type })];
        const [template] = await admin.rpc("pan.fsm.worksheet.template", "create", [[{ name: `Typed ${L.RUN}`, question_ids: [[0, 0, { name: "Limits", question_type: "number", has_lowest: true, lowest: 1.5 }]] }]]);
        await admin.open(`action-pan_field_service_worksheet.action_worksheet_template/${template}`);
        await admin.locator("div[name=order_type_ids] input").fill(`Type ${L.RUN}`);
        await admin.locator(".o-autocomplete--dropdown-item").first().click();
        await admin.locator(".o_form_button_save").click();
        const said = await notice(admin, "open work orders");
        ok(said.includes("Added to 2 open work orders."), said);
        ok((await admin.rpc("pan.fsm.worksheet", "search_count", [[["order_id", "in", ids]]])) === 2, "on both");
        await shot(admin, "desktop-worksheet-types");
        await admin.locator("div[name=question_ids] .o_data_row td").nth(1).click();
        const lowest = await admin.locator(".modal div[name=lowest] input").inputValue();
        ok(lowest === "1.5", lowest);
        await admin.locator(".modal .btn-close").click();
    }],
    ["X14", "a WebP in Photos is a JPEG on the report", async (ok) => {
        const id = await fresh();
        const webp = await tess.evaluate(() => {
            const canvas = Object.assign(document.createElement("canvas"), { width: 60, height: 40 });
            canvas.getContext("2d").fillRect(5, 5, 20, 20);
            return canvas.toDataURL("image/webp").split(",")[1];
        });
        const type = async (model, order) => (await admin.rpc("ir.attachment", "search_read", [[["res_model", "=", model], ["res_field", "in", ["photo", "image_1920"]]], ["mimetype"]], { order, limit: 1 }))[0].mimetype;
        await question(tess, "Photo of the burner").locator("input[type=file]").setInputFiles({ name: "p.webp", mimeType: "image/webp", buffer: Buffer.from(webp, "base64") });
        await until(async () => (await answers(id))["Photo of the burner"]);
        ok((await type("pan.fsm.worksheet.answer", "id desc")) === "image/jpeg", "in an answer");
        await tess.locator("div[name=pan_photo_ids] .o-kanban-button-new, div[name=pan_photo_ids] .o_field_x2many_kanban_row_add a, div[name=pan_photo_ids] button").first().tap();
        await tess.locator(".modal div[name=image_1920] input[type=file]").setInputFiles({ name: "p.webp", mimeType: "image/webp", buffer: Buffer.from(webp, "base64") });
        await tess.waitForTimeout(800);
        await tess.locator(".modal .o_form_button_save, .modal footer .btn-primary").first().tap();
        await tess.waitForSelector(".modal", { state: "detached" });
        if (await tess.locator(".o_form_button_save:visible").count()) await save(tess);
        ok((await admin.rpc("pan.fsm.photo", "search_count", [[["order_id", "=", id]]])) === 1 && (await type("pan.fsm.photo", "id desc")) === "image/jpeg", "in Photos");
    }],
    ["X17", "Sign and Finish wait for a choice between two answers", async (ok) => {
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await quick(tess);
        await save(tess);
        await put(otto, id, "Pressure", { value_number: 2.4 });
        await question(tess, "Pressure").locator("input").fill("1.6");
        await tapSave(tess);
        await question(tess, "Pressure").locator(".o_pan_theirs").waitFor();
        await notice(tess, "Choose which answer stays: Pressure");
        await tess.locator(".o_notification").first().waitFor({ state: "detached", timeout: 15000 });
        await tess.locator("div[name=signed_by] input").fill("Ada");
        await tess.locator("div[name=signature] .o_signature").first().tap();
        await draw(tess);
        for (const act of [() => tapSave(tess), () => press(tess, "pan_action_finish")]) {
            await act();
            await notice(tess, "Choose which answer stays: Pressure");
            await tess.waitForTimeout(500);
            const { y } = await question(tess, "Pressure").boundingBox();
            ok(y > 0 && y < 800 && !(await s.read(id, ["signature"])).signature, `not signed, and it is on the screen: ${Math.round(y)}`);
            await tess.locator(".o_notification").first().waitFor({ state: "detached", timeout: 15000 });
        }
        await shot(tess, "phone-worksheet-choose");
        await question(tess, "Pressure").getByText("Keep this one").tap();
        await save(tess);
        const r = await s.read(id, ["signature", "signed_by"]);
        ok(r.signature && r.signed_by === "Ada" && (await answers(id)).Pressure === "2.4 bar", "signed for the one they chose");
    }],
    ["X18", "1.500 in Dutch is not guessed, 1.5 is", async (ok) => {
        await admin.rpc("res.lang", "action_unarchive", [await admin.rpc("res.lang", "search", [[["code", "=", "nl_NL"], ["active", "=", false]]])]);
        for (const [lang, wrong, asks, right, now] of [
            ["nl_NL", "1.500", "1,5 of 1500", "1.5", "1,5 bar"],
            ["nl_NL", "-12.345", "-12,345 of -12345", "12,345", "12,345 bar"],
            ["en_US", "1,234", "1.234 or 1234", "0,500", "0.5 bar"],
        ]) {
            await admin.rpc("res.users", "write", [[s.users.tess], { lang }]);
            const id = await fresh();
            const pressure = question(tess, "Pressure").locator("input");
            await pressure.pressSequentially(wrong);
            const said = await question(tess, "Pressure").locator(".o_pan_which_number").innerText({ timeout: 3000 }).catch(() => "nothing");
            ok(said.includes(asks), said);
            await tapSave(tess);
            const why = await tess.locator(".o_notification").last().innerText({ timeout: 5000 }).catch(() => "nothing");
            ok(why.includes(asks) && !(await answers(id)).Pressure, why);
            if (wrong === "1.500") await shot(tess, "phone-worksheet-which-number");
            await pressure.fill(right);
            await save(tess);
            const [row] = await admin.rpc("pan.fsm.worksheet.answer", "search_read", [[["order_id", "=", id], ["name", "=", "Pressure"]], ["answer"]], { context: { lang } });
            ok(row.answer === now, `${right}: ${row.answer}`);
        }
    }],
    ["X19", "the bin at a photo asks first, and Replace Photo", async (ok) => {
        const id = await fresh();
        await photo(tess, "Photo of the burner");
        await until(async () => (await answers(id))["Photo of the burner"]);
        const box = question(tess, "Photo of the burner");
        ok(await box.getByText("Replace Photo").isVisible(), "says what it does");
        await box.locator("button[title='Remove photo']").tap();
        const dialog = tess.locator(".modal");
        await dialog.locator("footer .btn-secondary").tap({ timeout: 4000 }).catch(() => {});
        ok(await box.locator("img").isVisible(), "stays");
        await box.locator("button[title='Remove photo']").tap({ timeout: 4000 }).catch(() => {});
        await dialog.locator("footer .btn-primary").tap({ timeout: 4000 }).catch(() => {});
        await save(tess);
        ok(!(await answers(id))["Photo of the burner"], "gone when they say so");
    }],
    ["X20", "what was typed is not left for the next person on the phone", async (ok) => {
        const signIn = async (login) => {
            await tess.context().clearCookies();
            await tess.evaluate(() => localStorage.removeItem("web.lastConnectedUser"));
            await tess.goto(`${L.U}/web/login`);
            await tess.fill("#login", login);
            await tess.fill("#password", login);
            await tess.locator("button[type=submit]").first().tap();
            await tess.waitForSelector(".o_web_client");
        };
        const id = await fresh();
        await cut(tess, true);
        await boxOf(tess).fill("Spare key under the mat");
        await tapSave(tess);
        ok((await kept(tess, id)).length === 1, "kept for who typed it");
        const other = `pan_worksheet/another/${s.users.otto}/1`;
        await tess.evaluate((key) => {
            const at = Date.now() - 8 * 24 * 3600 * 1000;
            localStorage.setItem(key, JSON.stringify({ at: Date.now(), answers: {} }));
            localStorage.setItem(`${key}2`, JSON.stringify({ at, answers: {} }));
        }, other);
        await leave(tess, true);
        await cut(tess, false);
        await signIn("otto");
        ok(await until(async () => !(await kept(tess, id)).length), "gone when another person logs in");
        const left = await tess.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("pan_worksheet/")));
        ok(left.join() === other, `of another database, seven days: ${left}`);
        await signIn("tess");
    }],
    ["X22", "saved while the page was closing: not kept on the phone", async (ok) => {
        const id = await fresh();
        await cut(tess, true);
        await quick(tess);
        await boxOf(tess).fill("Saved after all");
        await tapSave(tess);
        await tess.waitForTimeout(500);
        await leave(tess, true);
        ok((await kept(tess, id)).length === 1, "kept");
        await put(tess, id, "Remarks", { value_text: "Saved after all" });
        await put(tess, id, "Valve closed", { value_check: "yes" });
        await cut(tess, false);
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_today_window`);
        ok(await until(async () => /2.1/.test(await tess.evaluate((key) => localStorage.getItem(key), (await kept(tess, id))[0])) && !/Saved after all/.test(await tess.evaluate(() => JSON.stringify(localStorage)))), "what was saved is gone, the pressure is not");
        await put(tess, id, "Pressure", { value_number: 2.1 });
        await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_today_window`);
        ok(await until(async () => !(await kept(tess, id)).length), "and then all of it");
    }],
    ["X23", "to another screen while the phone reads the photo", async (ok) => {
        await fresh();
        await tess.evaluate(() => {
            const { decode } = HTMLImageElement.prototype;
            HTMLImageElement.prototype.decode = async function () {
                await new Promise((resolve) => setTimeout(resolve, 3000));
                return decode.call(this);
            };
        });
        await photo(tess, "Photo of the burner");
        await tess.waitForTimeout(300);
        await tess.locator(".o_breadcrumb a, .o_back_button, .breadcrumb-item a").first().tap();
        await tess.waitForSelector(".o_pan_answer", { state: "detached" });
        const said = await notice(tess, "make it again").catch(() => "nothing");
        ok(said.includes("Photo of the burner"), said);
        ok(!tess.errors.length && !(await tess.locator(".o_error_dialog").count()), tess.errors.join(" "));
    }],
    ["X21", "long words and units, and why the office cannot type", async (ok) => {
        const [template] = await admin.rpc("pan.fsm.worksheet.template", "create", [[{ name: `Long ${L.RUN}`, question_ids: [
            [0, 0, { name: "Verwarmingsketelonderhoudscontractnummeraanduidingsplaatje", question_type: "number", unit: "kilowattuur per vierkante meter per jaar" }],
        ] }]]);
        const id = await s.order({});
        await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: template }]]);
        await openOrder(tess, id);
        const [[left, , width]] = await sizes(tess.locator(".o_pan_answer label"));
        const [[, , input]] = await sizes(tess.locator(".o_pan_answer input"));
        const wide = await tess.evaluate(() => { const el = document.querySelector(".o_content"); return el.scrollWidth - el.clientWidth; });
        ok(left + width <= 390 && input >= 150 && wide <= 0, `${width} ${input} ${wide}`);
        await tess.locator(".o_pan_answer").scrollIntoViewIfNeeded();
        await shot(tess, "phone-worksheet-long");
        await admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Ada" }]);
        await admin.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        await admin.getByRole("tab", { name: "Worksheets" }).click();
        ok(await admin.locator(".o_pan_why_readonly:visible").count(), "the office reads why");
        await admin.waitForTimeout(500);
        await shot(admin, "desktop-worksheet-signed");
    }],
    ["X15", "no error in the browser", async (ok) => {
        const errors = [...admin.errors, ...tess.errors, ...otto.errors];
        ok(!errors.length, errors.join(" | "));
    }],
]);
