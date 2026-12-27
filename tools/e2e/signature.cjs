// Signing on a phone when something goes wrong: the name comes after the signature, the
// connection is gone. ODOO_URL. SHOTS=directory: pictures.
const L = require("./lib.cjs");
let admin, s, tess;

const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 200)))
        if (await fn()) return true;
    return false;
};
const openOrder = async (id) => {
    await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work_window/${id}`);
    await tess.waitForSelector(".o_form_view h1");
};
const fresh = async (title, vals = {}) => {
    const id = await s.order({ pan_title: `${title} ${L.RUN}`, ...vals });
    await openOrder(id);
    return id;
};
const name = () => tess.locator("div[name=signed_by] input");
const drawn = () => tess.locator("div[name=signature] img[src^='data:']");
const tapSave = () => tess.locator(".o_form_button_save:visible").first().tap({ timeout: 3000 }).catch(() => {});
const saved = () => tess.waitForSelector(".o_form_button_save:visible", { state: "detached" });
const finish = async () => {
    const button = tess.locator("button[name=pan_action_finish]:visible");
    await button.scrollIntoViewIfNeeded();
    await button.tap();
};
const close = async () => {
    const box = tess.locator(".o_notification_close");
    while (await box.count()) await box.first().tap({ timeout: 2000 }).catch(() => {});
};
/** With a finger. ``before``: what happens while they draw. */
const draw = async (before = async () => {}) => {
    await tess.locator("div[name=signature] .o_signature, div[name=signature] img").first().tap();
    const canvas = await tess.waitForSelector(".modal canvas");
    await tess.waitForTimeout(800);
    const { x, y, width, height } = await canvas.boundingBox();
    const draws = tess.locator(".modal").getByText("Draw", { exact: true });
    if (await draws.count()) await draws.first().tap();
    await tess.mouse.move(x + 40, y + height / 2);
    await tess.mouse.down();
    await tess.mouse.move(x + width / 2, y + 20, { steps: 8 });
    await tess.mouse.up();
    await before();
    await tess.locator(".modal footer .btn-primary").tap();
    await tess.waitForSelector(".modal", { state: "detached" });
};
const offline = (on) => tess.context().setOffline(on);

L.run([
    ["S01", "a name typed after the signature was saved", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        tess = await L.login("tess", { phone: true });
        const id = await fresh("Name later");
        await draw();
        await tapSave();
        await saved();
        await name().pressSequentially("Ada Lovelace");
        await name().blur();
        ok(await name().count(), "can still be corrected");
        await tapSave();
        ok(await until(async () => (await s.read(id, ["signed_by"])).signed_by === "Ada Lovelace", 4000), "is saved with Save");
        await openOrder(id);
        ok(!(await name().count()) && (await tess.locator("div[name=signed_by]").innerText()).includes("Ada"), "and stays from then on");
    }],
    ["S02", "a name typed after the signature, and Finish", async (ok) => {
        const id = await fresh("Name and Finish");
        await draw();
        await tapSave();
        await saved();
        await name().pressSequentially("Ada Lovelace");
        await finish();
        await tess.waitForSelector(".o_pan_fsm_today", { timeout: 8000 }).catch(() => {});
        const r = await s.read(id, ["is_closed", "signed_by"]);
        ok(r.is_closed && r.signed_by === "Ada Lovelace", JSON.stringify(r));
    }],
    ["S03", "the connection goes while the customer signs", async (ok) => {
        const id = await fresh("Signed offline");
        await name().fill("Ada");
        await draw(() => offline(true));
        ok(await drawn().waitFor({ timeout: 4000 }).then(() => true, () => false), "the signature is on the screen");
        await tapSave();
        await tess.waitForTimeout(1500);
        ok((await drawn().count()) === 1, "also after a Save that does not arrive");
        if (process.env.SHOTS) await tess.screenshot({ path: `${process.env.SHOTS}/phone-signed-offline.png` });
        await offline(false);
        await tess.waitForTimeout(3000);
        await close();
        await tapSave();
        await until(async () => (await s.read(id, ["signature"])).signature, 5000);
        const r = await s.read(id, ["signature", "signed_by"]);
        ok(r.signature && r.signed_by === "Ada", `saved: ${Boolean(r.signature)} ${r.signed_by}`);
    }],
    ["S05", "closing the page without a connection asks first", async (ok) => {
        await fresh("Closed offline");
        await name().fill("Ada");
        await draw(() => offline(true));
        const asked = [];
        tess.once("dialog", (d) => (asked.push(d.type()), d.dismiss()));
        await tess.reload({ timeout: 8000 }).catch(() => {});
        ok(asked[0] === "beforeunload", "asked");
        await tess.waitForTimeout(500);
        ok((await drawn().count()) === 1, "and it is still there");
        await offline(false);
        await tess.waitForTimeout(3000);
        await tapSave();
        await saved();
    }],
    ["S04", "Save and Finish without a connection say so every time", async (ok) => {
        const id = await fresh("Said offline");
        await name().fill("Ada");
        await offline(true);
        await tapSave();
        await tess.locator(".o_notification", { hasText: "Connection lost" }).waitFor();
        await close();
        for (const press of [tapSave, finish]) {
            await press();
            const box = tess.locator(".o_notification", { hasText: "No connection. Not saved yet." });
            ok(await box.waitFor({ timeout: 4000 }).then(() => true, () => false), "said");
            await tess.evaluate(() => document.querySelector(".o_content").scrollTo(0, 0));
            const [said, button] = [await box.boundingBox().catch(() => {}), await tess.locator(".o_form_button_save:visible").first().boundingBox()];
            ok(said && (said.y > button.y + button.height || said.y + said.height < button.y), "not over Save");
            if (process.env.SHOTS) await tess.screenshot({ path: `${process.env.SHOTS}/phone-no-connection.png` });
            ok(await box.waitFor({ state: "detached", timeout: 8000 }).then(() => true, () => false), "closes itself");
        }
        await offline(false);
        await tess.waitForTimeout(3000);
        await tapSave();
        await saved();
        await offline(true);
        await finish(); // nothing left to save
        ok(await tess.locator(".o_notification", { hasText: "No connection. Try again later." }).waitFor({ timeout: 4000 }).then(() => true, () => false), "also with nothing to save");
        await offline(false);
        ok(await until(async () => (await s.read(id, ["signed_by"])).signed_by === "Ada"), "saved when it is back");
    }],
    ["S06", "the connection is gone before they sign", async (ok) => {
        const id = await fresh("Offline before");
        await tess.waitForTimeout(1500);
        await name().fill("Ada");
        await offline(true);
        await draw();
        ok((await drawn().count()) === 1, "the signature is on the screen");
        await offline(false);
        await tess.waitForTimeout(3000);
        await tapSave();
        ok(await until(async () => (await s.read(id, ["signature"])).signature), "and saved when it is back");
        // It went before the pad was there.
        await tess.route("**/web/sign/get_fonts/**", (route) => route.abort("internetdisconnected"));
        await fresh("Never loaded");
        for (const time of ["first", "second"]) {
            await tess.locator("div[name=signature] .o_signature").first().tap();
            const said = tess.locator(".o_notification", { hasText: "No connection. Try again later." });
            ok(await said.first().waitFor({ timeout: 4000 }).then(() => true, () => false), `said at the ${time} tap`);
            await close();
        }
        await tess.unroute("**/web/sign/get_fonts/**");
        await draw();
        ok((await drawn().count()) === 1, "and it opens after all");
        await tapSave();
        await saved();
    }],
    ["S07", "a colleague let the customer sign meanwhile", async (ok) => {
        const removes = tess.locator("button[name=pan_action_remove_signature]:visible");
        for (const [what, act] of [["Save", tapSave], ["Finish", finish]]) {
            const id = await fresh(`Signed meanwhile ${what}`);
            await name().fill("Ada");
            await admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Bea" }]);
            await draw();
            await act();
            const asked = tess.locator(".modal", { hasText: "The customer signed meanwhile." });
            ok(await asked.waitFor({ timeout: 5000 }).then(() => true, () => false), `${what} says why`);
            if (process.env.SHOTS) await tess.screenshot({ path: `${process.env.SHOTS}/phone-signed-meanwhile.png` });
            await tess.locator(".modal").getByText("Keep", { exact: true }).tap({ timeout: 3000 }).catch(() => {});
            ok((await name().inputValue().catch(() => "")) === "Ada", "Keep keeps it");
            await tess.locator(".modal footer .btn-primary").tap({ timeout: 1500 }).catch(() => {});
            await tess.locator(".o_form_button_cancel:visible").first().tap();
            await tess.locator(".modal").getByText("Discard changes", { exact: true }).last().tap();
            ok(await removes.waitFor({ timeout: 5000 }).then(() => true, () => false), "after Discard the signed order is on the screen");
            ok((await tess.locator("div[name=signed_by]").innerText()).includes("Bea"), "with who signed");
        }
    }],
    ["S08", "leaving an order that was signed meanwhile", async (ok) => {
        const id = await fresh("Left signed");
        await name().fill("Ada");
        await admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Bea" }]);
        const back = () => tess.locator(".o_breadcrumb a, .o_back_button, .breadcrumb-item a").first().tap();
        const asked = tess.locator(".modal", { hasText: "The customer signed meanwhile." });
        await back();
        ok(await asked.waitFor({ timeout: 5000 }).then(() => true, () => false), "says why");
        await asked.getByText("Keep", { exact: true }).tap();
        ok((await name().inputValue()) === "Ada", "Keep stays");
        await back();
        await asked.getByText("Discard changes", { exact: true }).tap();
        ok(await tess.waitForSelector(".o_form_view", { state: "detached", timeout: 5000 }).then(() => true, () => false), "Discard leaves");
        ok((await s.read(id, ["signed_by"])).signed_by === "Bea", "and nothing changed");
    }],
    ["S09", "no script errors on the way", async (ok) => ok(!tess.errors.length, tess.errors.join(" "))],
]);
