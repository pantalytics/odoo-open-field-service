// Shared by the browser scenarios: a session per user, own data over RPC, pass and fail lines.
const { chromium } = require("playwright");
const U = process.env.ODOO_URL || "http://127.0.0.1:8069";
const RUN = Date.now().toString(36);
const results = [];

function check(id, ok, detail = "") {
    results.push([id, !!ok]);
    console.log(`${ok ? "PASS" : "FAIL"} ${id}${detail ? "  " + detail : ""}`);
}

let browser;
async function login(user, { phone = false } = {}) {
    browser ||= await chromium.launch();
    const context = await browser.newContext({
        viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
        ...(phone && { hasTouch: true, isMobile: true, deviceScaleFactor: 2 }),
        timezoneId: "Europe/Amsterdam",
    });
    const page = await context.newPage();
    page.errors = [];
    page.on("pageerror", (e) => page.errors.push(["JS", e.stack || e, e.cause && `Cause: ${e.cause.stack || e.cause}`].filter(Boolean).join(" ")));
    // Odoo catches an error of a screen and shows "Oops!".
    page.on("console", async (m) => {
        if (m.type() !== "error" || !/OwlError|Uncaught/.test(m.text())) return;
        const at = page.errors.push(m.text()) - 1;
        const why = await m.args()[0]?.evaluate((e) => e?.cause && String(e.cause.stack || e.cause)).catch(() => "");
        if (why) page.errors[at] += ` ${why}`;
    });
    page.on("response", (r) => r.status() >= 500 && page.errors.push(`${r.status()} ${r.url()}`));
    // The page that is left may have been reading something: that is no error of the screen.
    const goto = page.goto.bind(page);
    page.goto = async (...args) => {
        const before = page.errors.length;
        const answer = await goto(...args);
        const others = page.errors.splice(before).filter((text) => !/Caused by: ConnectionLostError/.test(text));
        page.errors.push(...others);
        return answer;
    };
    await page.goto(U + "/web/login");
    await page.fill("#login", user);
    await page.fill("#password", user);
    await page.click("button[type=submit]");
    await page.waitForSelector(".o_navbar, .o_web_client", { timeout: 60000 });
    page.rpc = async (model, method, args = [], kwargs = {}) => {
        const r = await context.request.post(`${U}/web/dataset/call_kw/${model}/${method}`, {
            data: { jsonrpc: "2.0", method: "call", params: { model, method, args, kwargs } },
        });
        const j = await r.json();
        if (j.error) throw new Error(j.error.data?.message || j.error.message);
        return j.result;
    };
    page.open = async (path) => {
        await page.goto(`${U}/odoo/${path}`);
        await page.waitForSelector(".o_action_manager > *");
        await page.waitForLoadState("networkidle", { timeout: 3000 }).catch(() => {});
    };
    return page;
}

// The scenarios of one file, each on its own: one that dies does not stop the next.
async function run(scenarios) {
    const only = process.argv.slice(2);
    for (const [id, what, fn] of scenarios) {
        // The first one signs in and makes the data the others use.
        if (only.length && id !== scenarios[0][0] && !only.includes(id)) continue;
        const before = results.length;
        try {
            await fn((ok, detail) => check(`${id} ${what}`, ok, detail));
            if (results.length === before) check(`${id} ${what}`, false, "checked nothing");
        } catch (e) {
            if (process.env.SHOTS)
                for (const [i, page] of browser.contexts().flatMap((c) => c.pages()).entries())
                    await page.screenshot({ path: `${process.env.SHOTS}/failed-${id}-${i}.png` }).catch(() => {});
            check(`${id} ${what}`, false, String(e).split("\n").slice(0, 3).join(" | ").slice(0, 400));
        }
    }
    await browser?.close();
    const failed = results.filter(([, ok]) => !ok).length;
    console.log(`${results.length - failed} passed, ${failed} failed`);
    process.exit(failed ? 1 : 0);
}

const utc = (d) => d.toISOString().slice(0, 19).replace("T", " ");
const hours = (n) => utc(new Date(Date.now() + n * 3600e3));

// Two technicians, a planner and a customer, made by the administrator.
async function setup(admin) {
    const [grp] = await Promise.all([
        admin.rpc("ir.model.data", "search_read", [
            [["model", "=", "res.groups"], ["name", "in", ["group_fsm_dispatcher", "group_fsm_manager", "group_user"]], ["module", "in", ["base", "fieldservice"]]],
            ["name", "res_id"],
        ]),
    ]);
    const g = Object.fromEntries(grp.map((r) => [r.name, r.res_id]));
    const user = async (login, name, groups) => {
        const found = await admin.rpc("res.users", "search", [[["login", "=", login]]]);
        if (found.length) return found[0];
        return (await admin.rpc("res.users", "create", [[{
            login, name, password: login, email: `${login}@example.com`, tz: "Europe/Amsterdam",
            group_ids: [[6, 0, groups]],
        }]]))[0];
    };
    const tess = await user("tess", "Tess Technician", [g.group_user]);
    const otto = await user("otto", "Otto Other", [g.group_user]);
    const pia = await user("pia", "Pia Planner", [g.group_fsm_dispatcher]);
    const worker = async (uid) => {
        const all = (await admin.rpc("fsm.person", "search_read", [[], ["pan_user_id"]])).filter((p) => p.pan_user_id?.[0] === uid).map((p) => p.id);
        return all.length ? all[0] : (await admin.rpc("fsm.person", "create", [[{ pan_user_id: uid }]]))[0];
    };
    const employee = async (uid, name) => {
        const found = await admin.rpc("hr.employee", "search", [[["user_id", "=", uid]]]);
        if (!found.length) await admin.rpc("hr.employee", "create", [[{ name, user_id: uid }]]);
    };
    await employee(tess, "Tess Technician");
    await employee(otto, "Otto Other");
    const t = await worker(tess), o = await worker(otto);
    const [customer] = await admin.rpc("res.partner", "create", [[{
        name: `Bakery ${RUN}`, email: "bakery@example.com", phone: "+31 20 123 4567",
        street: "Keizersgracht 1", zip: "1015 CJ", city: "Amsterdam", is_company: true,
    }]]);
    const [location] = await admin.rpc("fsm.location", "create", [[{ partner_id: customer, owner_id: customer }]]);
    const order = async (vals = {}) => (await admin.rpc("fsm.order", "create", [[{
        location_id: location, person_id: t, pan_title: `Boiler ${RUN}`,
        scheduled_date_start: hours(0), scheduled_duration: 1, ...vals,
    }]]))[0];
    const read = async (id, fields) => (await admin.rpc("fsm.order", "read", [[id], fields]))[0];
    return { users: { tess, otto, pia }, tess: t, otto: o, customer, location, order, read };
}

const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGPUiDrBgA0wYRUdtBIABbMBWhzDM6AAAAAASUVORK5CYII=", "base64");
module.exports = { U, RUN, PNG, login, run, setup, hours, utc };
