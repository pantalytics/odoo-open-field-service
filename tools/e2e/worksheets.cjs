// Worksheets on a phone and in the office. ODOO_URL; needs pan_field_service_worksheet.
// SHOTS=directory: pictures for docs/screenshots.
const L = require("./lib.cjs");
const W = require("./worksheet_lib.cjs");
const { until, shot, openOrder, fresh, question, answers, save, dialogs, press, draw, quick, photo, picture, notice } = W;
let admin, s, tess, otto, template;

L.run([
    ["W01", "a manager makes a template on the form", async (ok) => {
        await W.setup();
        ({ admin, s, tess, template } = W.w);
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
        ok(await until(async () => (await answers(id)).Pressure === "2.1 bar", 40000), "saved by itself");
        ok(await until(async () => !(await tess.locator(".o_form_button_save:visible").count())), "nothing left to save");
    }],
    ["W09", "no Sign without what is required, and what is signed is locked", async (ok) => {
        const id = await fresh();
        await press(tess, "pan_action_sign");
        const said = await notice(tess, "Answer these questions first");
        ok(said.includes("Boiler maintenance: Valve closed, Pressure"), said);
        const marked = await tess.locator(".o_pan_missing").evaluateAll((all) => all.map((el) => el.dataset.question));
        ok(`${marked}` === "Valve closed,Pressure", `marked: ${marked}`);
        ok(await until(() => question(tess, "Valve closed").evaluate((el) => {
            const { top, bottom } = el.getBoundingClientRect();
            return top > 0 && bottom < innerHeight;
        })), "the first one is on the screen");
        await shot(tess, "phone-worksheet-required");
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
    ["W15", "typed just after Save, and that save brings an answer of somebody else", async (ok) => {
        const id = await fresh({ person_ids: [[4, s.otto]] });
        await quick(tess);
        await save(tess);
        const remarks = question(tess, "Remarks").locator("textarea");
        const notes = tess.locator("div[name=resolution] .odoo-editor-editable");
        await remarks.fill("Mine");
        const put = (vals) => admin.rpc("pan.fsm.worksheet.answer", "search", [[["order_id", "=", id], ["name", "=", "Remarks"]]])
            .then((ids) => admin.rpc("pan.fsm.worksheet.answer", "write", [ids, vals]));
        await put({ value_text: "Theirs" });
        await tess.route("**/web_save", async (route) => (await tess.waitForTimeout(2500), route.continue()));
        await tess.locator(".o_form_button_save:visible").first().tap();
        await tess.waitForTimeout(300);
        await remarks.fill("Mine, and more");
        await question(tess, "Serial number").locator("input").fill("SN 7");
        await tess.locator("div[name=signed_by] input").fill("Ada");
        await notes.tap();
        await tess.keyboard.type("New valve");
        await notes.blur();
        await question(tess, "Remarks").locator(".o_pan_theirs").waitFor();
        await tess.unroute("**/web_save");
        const there = await question(tess, "Remarks").innerText();
        ok(there.includes("Mine, and more") && (await remarks.inputValue()) === "Theirs", there.replace(/\s+/g, " "));
        const typed = [
            await tess.locator("div[name=signed_by] input").inputValue(),
            (await notes.innerText()).trim(),
            await question(tess, "Serial number").locator("input").inputValue(),
        ].join();
        ok(typed === "Ada,New valve,SN 7", typed);
        await question(tess, "Remarks").getByText("Use mine").tap();
        await save(tess);
        const [now, order] = [await answers(id), await s.read(id, ["signed_by"])];
        ok(now.Remarks === "Mine, and more" && now["Serial number"] === "SN 7" && order.signed_by === "Ada", JSON.stringify([now, order]));
    }],
    ["W16", "the signature of a question without a connection", async (ok) => {
        const id = await fresh();
        await quick(tess);
        await save(tess);
        await tess.waitForTimeout(1000);
        await tess.context().setOffline(true);
        await question(tess, "Tenant").locator(".o_signature").tap();
        const canvas = await tess.waitForSelector(".modal canvas", { timeout: 5000 }).catch(() => {});
        ok(canvas, "the pad opens");
        if (canvas) {
            await tess.waitForTimeout(800);
            const { x, y, width, height } = await canvas.boundingBox();
            await tess.mouse.move(x + 40, y + height / 2);
            await tess.mouse.down();
            await tess.mouse.move(x + width / 2, y + 20, { steps: 8 });
            await tess.mouse.up();
            await tess.locator(".modal footer .btn-primary").tap();
            await question(tess, "Tenant").locator("input").fill("Tom");
        }
        await tess.context().setOffline(false);
        await tess.waitForTimeout(500);
        await save(tess);
        ok(await until(async () => (await answers(id)).Tenant?.includes("Tom")), "saved when it is back");
    }],
    ["W17", "a colleague let the customer sign meanwhile", async (ok) => {
        const sign = (id) => admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Bea" }]);
        const removes = () => tess.locator("button[name=pan_action_remove_signature]:visible").waitFor({ timeout: 8000 }).then(() => true, () => false);
        const id = await fresh();
        await quick(tess);
        await save(tess);
        await question(tess, "Remarks").locator("textarea").fill("Late");
        await tess.locator("div[name=signed_by] input").fill("Ada");
        await sign(id);
        await tess.locator(".o_form_button_save:visible").first().tap();
        await tess.locator(".modal", { hasText: "The customer signed meanwhile." }).getByText("Discard changes", { exact: true }).tap({ timeout: 8000 }).catch(() => {});
        ok(await removes(), "after Discard the signed order");
        // Nothing typed.
        const other = await fresh();
        await quick(tess);
        await save(tess);
        await press(tess, "pan_action_start");
        await tess.locator("button[name=pan_action_stop]:visible").waitFor();
        await tess.rpc("fsm.order", "pan_action_stop", [[other]]);
        await sign(other);
        await press(tess, "pan_action_sign");
        ok(await removes(), "a button that comes too late shows it too");
        await tess.locator(".modal footer .btn-primary").first().tap({ timeout: 3000 }).catch(() => {});
    }],
    ["W18", "a photo that was not saved, and somebody else answered", async (ok) => {
        const id = await fresh();
        await tess.route("**/web_save", (route) => route.abort("internetdisconnected"));
        await photo(tess, "Photo of the burner");
        await until(() => tess.evaluate(() => Object.keys(localStorage).some((k) => k.startsWith("pan_worksheet/"))));
        const ids = await admin.rpc("pan.fsm.worksheet.answer", "search", [[["order_id", "=", id], ["name", "=", "Photo of the burner"]]]);
        await admin.rpc("pan.fsm.worksheet.answer", "write", [ids, { photo: L.PNG.toString("base64") }]);
        await tess.evaluate(() => Object.defineProperty(document, "visibilityState", { get: () => "visible" }));
        tess.once("dialog", (d) => d.accept());
        await tess.reload();
        ok((await notice(tess, "make it again").catch(() => "nothing")).includes("Photo of the burner"), "named");
        await tess.unroute("**/web_save");
    }],
    ["W14", "no error in the browser", async (ok) => {
        const errors = [...admin.errors, ...tess.errors, ...(otto?.errors || [])];
        ok(!errors.length, errors.join(" | "));
    }],
]);
