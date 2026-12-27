// Questions that are only shown at some answer. ODOO_URL; needs pan_field_service_worksheet.
const L = require("./lib.cjs");
const W = require("./worksheet_lib.cjs");
const { until, shot, openOrder, question, answers, save, press, notice, photo } = W;
let admin, s, tess, template, made;

const q = (key, name, question_type, more = {}) => [0, 0, { key, name, question_type, ...more }];
const fresh = async (page = tess) => {
    const id = await s.order({ pan_title: "Leak check" });
    await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: template }]]);
    await openOrder(page, id);
    return id;
};
const names = (page = tess) => page.locator(".o_pan_answer").evaluateAll((all) => all.map((el) => el.dataset.question));
const is = async (want, page) => until(async () => JSON.stringify(await names(page)) === JSON.stringify(want), 5000);
const yes = (page, name, answer = "Yes") => question(page, name).getByText(answer, { exact: true }).tap();
const progress = () => tess.locator(".o_pan_progress").innerText();
const rows = (page) => page.locator("div[name=question_ids] .o_data_row");
const noErrors = (ok) => ok([admin, tess].every((page) => !page.errors.length), [admin, tess].flatMap((p) => p.errors).join(" ").slice(0, 300) || "no errors");

L.run([
    ["B500", "a manager makes the questions in one go", async (ok) => {
        await W.setup();
        ({ admin, s, tess } = W.w);
        [template] = await admin.rpc("pan.fsm.worksheet.template", "create", [[{
            name: "Leak check",
            question_ids: [
                q("leak", "Leak found?", "check", { required: true }),
                q("where", "Where is the leak?", "text", { required: true, condition_key: "leak", condition_values: ["yes"] }),
                q("litres", "Litres a day", "number", { condition_key: "where" }),
                q("photo", "Photo of the leak", "photo", { required: true, condition_key: "leak", condition_values: ["yes"] }),
                q("rest", "Remarks", "long_text"),
            ].map((line, i) => (line[2].sequence = i, line)),
        }]]);
        await admin.open("action-pan_field_service_worksheet.action_worksheet_template/new");
        await admin.locator("div[name=name] input, div[name=name] textarea").first().fill(`Leak ${L.RUN}`);
        const box = admin.locator(".modal");
        const add = async (name, type, more = async () => {}) => {
            await admin.locator("div[name=question_ids] .o_field_x2many_list_row_add a").click();
            await box.locator("div[name=name] input, div[name=name] textarea").first().fill(name);
            await box.locator("div[name=question_type] select, div[name=question_type] input").first().click();
            await admin.locator(".o_select_menu_item", { hasText: new RegExp(`^${type}$`) }).click();
            await more();
            await box.getByText("Save & Close").click();
            await box.waitFor({ state: "detached" });
        };
        const condition = box.locator(".o_pan_condition");
        await add("Leak found?", "Yes or no");
        await add("How bad?", "Choice", async () => {
            for (const [at, name] of ["A drop", "Wet"].entries()) {
                await box.locator("div[name=option_ids] .o_field_x2many_list_row_add a").click();
                await box.locator("div[name=option_ids] .o_data_row").nth(at).locator("input").fill(name);
            }
            await condition.locator("select").selectOption({ label: "Leak found?" });
            ok((await condition.getByText("Yes").getAttribute("aria-pressed")) === "true", "Yes to begin with");
        });
        await add("Photo of the leak", "Photo", async () => {
            await condition.locator("select").selectOption({ label: "How bad?" });
            await condition.getByText("Wet", { exact: true }).click();
            ok(await until(async () => (await condition.getByText("Wet", { exact: true }).getAttribute("aria-pressed")) === "true"), "Wet");
            await shot(admin, "desktop-worksheet-condition");
        });
        const texts = () => rows(admin).locator("td[name=condition_key]").allInnerTexts();
        ok(JSON.stringify(await texts()) === '["","Leak found?: Yes","How bad?: Wet"]', JSON.stringify(await texts()));
        await admin.locator(".o_form_button_save").click();
        const found = () => admin.rpc("pan.fsm.worksheet.template", "search", [[["name", "=", `Leak ${L.RUN}`]]]);
        await until(async () => ([made] = await found()) && made);
        ok(made, "saved in one go");
        ok(JSON.stringify(await texts()) === '["","Leak found?: Yes","How bad?: Wet"]', `after saving ${JSON.stringify(await texts())}`);
        await shot(admin, "desktop-worksheet-conditions");
        noErrors(ok);
    }],
    ["B501", "opened again, and what a later question cannot be", async (ok) => {
        await admin.open(`action-pan_field_service_worksheet.action_worksheet_template/${made}`);
        await rows(admin).nth(1).locator("[name=name]").click();
        const box = admin.locator(".modal"), select = box.locator(".o_pan_condition select");
        await select.waitFor();
        ok(JSON.stringify(await select.locator("option").allInnerTexts()) === '["Always","Leak found?"]', "only what is before it");
        await box.locator(".o_pan_condition").getByText("No", { exact: true }).click();
        await box.locator("footer .btn-primary").first().click();
        await box.waitFor({ state: "detached" });
        await until(async () => /Yes, No/.test(await rows(admin).nth(1).innerText()));
        ok(/Leak found\?: Yes, No/.test(await rows(admin).nth(1).innerText()), "both");
        await admin.locator(".o_form_button_save").click();
        await until(async () => !(await admin.locator(".o_form_button_save:visible").count()));
        // The first one below the second one.
        const middle = async (i) => {
            const box = await rows(admin).nth(i).locator(".o_row_handle").boundingBox();
            return [box.x + box.width / 2, box.y + box.height / 2];
        };
        const [from, over, to] = [await middle(0), await middle(1), await middle(2)];
        await admin.mouse.move(...from);
        await admin.mouse.down();
        await admin.mouse.move(...over, { steps: 10 });
        await admin.mouse.move(to[0], to[1] + 5, { steps: 10 });
        await admin.mouse.up();
        ok(await until(async () => /Leak found/.test(await rows(admin).nth(2).innerText()), 5000), "moved");
        ok(await rows(admin).locator(".text-danger", { hasText: "Leak found?" }).count(), "it is red");
        await admin.locator(".o_form_button_save").click();
        const said = admin.locator(".modal, .o_notification").filter({ hasText: "has to come after it" });
        ok(await until(() => said.count(), 8000), "refused with the reason");
        await shot(admin, "desktop-worksheet-condition-refused");
        await admin.locator(".modal .btn-close, .modal footer button").first().click({ timeout: 3000 }).catch(() => {});
        await admin.locator(".o_form_button_cancel").click();
        noErrors(ok);
    }],
    ["B502", "a question comes and goes with the answer", async (ok) => {
        const id = await fresh();
        ok(await is(["Leak found?", "Remarks"]) && (await progress()) === "0/2", await progress());
        await shot(tess, "phone-worksheet-condition-before");
        await yes(tess, "Leak found?");
        ok(await is(["Leak found?", "Where is the leak?", "Photo of the leak", "Remarks"]), JSON.stringify(await names()));
        await question(tess, "Where is the leak?").locator("input").pressSequentially("Kitchen");
        ok(await is(["Leak found?", "Where is the leak?", "Litres a day", "Photo of the leak", "Remarks"]), "and the next one of the chain");
        ok((await question(tess, "Where is the leak?").locator("input").inputValue()) === "Kitchen", "typed on");
        await question(tess, "Leak found?").scrollIntoViewIfNeeded();
        await shot(tess, "phone-worksheet-condition");
        await press(tess, "pan_action_sign");
        const said = await notice(tess, "Answer these questions first");
        ok(/Photo of the leak/.test(said) && !/Where/.test(said), said);
        await yes(tess, "Leak found?", "No");
        ok(await is(["Leak found?", "Remarks"]) && (await progress()) === "1/2", await progress());
        await yes(tess, "Leak found?");
        ok((await question(tess, "Where is the leak?").locator("input").inputValue()) === "Kitchen", "the answer is back");
        await photo(tess, "Photo of the leak");
        await question(tess, "Photo of the leak").locator("img").waitFor();
        await save(tess);
        ok((await answers(id))["Where is the leak?"] === "Kitchen", "saved");
        noErrors(ok);
    }],
    ["B503", "what is no number does not stop them when it is hidden", async (ok) => {
        const id = await fresh();
        await yes(tess, "Leak found?");
        await question(tess, "Where is the leak?").locator("input").fill("Kitchen");
        await question(tess, "Litres a day").locator("input").fill("1.8.5");
        await yes(tess, "Leak found?", "No");
        ok(await is(["Leak found?", "Remarks"]), "hidden");
        await press(tess, "pan_action_sign");
        ok(await until(() => tess.locator("div[name=signature]:visible").count()), "a place to sign");
        const done = await answers(id);
        ok(done["Leak found?"] === "No" && done["Where is the leak?"] === "Kitchen" && !done["Litres a day"], JSON.stringify(done));
        const page = await admin.context().request.get(`${L.U}/report/html/pan_field_service.report_work_order/${id}`);
        const report = await page.text();
        ok(report.includes("Leak found?") && !report.includes("Kitchen"), "not on the report");
        noErrors(ok);
    }],
    ["B504", "the office sees the same", async (ok) => {
        const id = await s.order({ pan_title: "Leak check" });
        await admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: template }]]);
        await admin.open(`action-fieldservice.action_fsm_operation_order/${id}`);
        await admin.locator(".nav-link", { hasText: "Worksheets" }).click();
        ok(await is(["Leak found?", "Remarks"], admin), JSON.stringify(await names(admin)));
        await question(admin, "Leak found?").getByText("Yes", { exact: true }).click();
        ok(await is(["Leak found?", "Where is the leak?", "Photo of the leak", "Remarks"], admin), "with Yes");
        await shot(admin, "desktop-worksheet-condition-office");
        await admin.locator(".o_form_button_cancel").click();
        noErrors(ok);
    }],
]);
