// Shared by the scenarios of the worksheets: who takes part, the template and what a thumb does.
const L = require("./lib.cjs");
const w = {}; // admin, s, tess and the template, after setup()

const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 200)))
        if (await fn()) return true;
    return false;
};
const shot = async (page, name, options = {}) => {
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, ...options });
};
const openOrder = async (page, id) => {
    await page.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
    await page.waitForSelector(".o_form_view h1");
};
const fresh = async (vals = {}) => {
    const id = await w.s.order({ pan_title: "Boiler maintenance", ...vals });
    await w.admin.rpc("pan.fsm.worksheet", "create", [[{ order_id: id, template_id: w.template }]]);
    await openOrder(w.tess, id);
    return id;
};
const question = (page, name) => page.locator(`.o_pan_answer[data-question="${name}"]`);
const answers = async (id) => {
    const rows = await w.admin.rpc("pan.fsm.worksheet.answer", "search_read", [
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

const notice = async (page, words) => {
    const box = page.locator(".o_notification", { hasText: words }).last();
    await box.waitFor({ timeout: 15000 });
    return (await box.innerText()).replace(/\s+/g, " ").trim();
};

async function setup() {
    w.admin = await L.login("admin");
    w.s = await L.setup(w.admin);
    w.tess = await L.login("tess", { phone: true });
    const q = (name, question_type, more = {}) => [0, 0, { name, question_type, ...more }];
    [w.template] = await w.admin.rpc("pan.fsm.worksheet.template", "create", [[{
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
}

module.exports = { w, setup, until, shot, openOrder, fresh, question, answers, save, dialogs, press, draw, quick, photo, picture, notice };
