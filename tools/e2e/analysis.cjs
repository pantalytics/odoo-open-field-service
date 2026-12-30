// The report of the manager: pivot, graph and list. Set LOAD=20000 for the time it takes.
const L = require("./lib.cjs");
const LOAD = Number(process.env.LOAD || 0);
const LIMIT = Number(process.env.LIMIT_MS || 8000);
const shot = (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
let admin, s;
const report = async (page) => {
    const start = Date.now();
    await page.goto(`${L.U}/odoo/action-pan_field_service.action_pan_fsm_report`);
    await page.waitForSelector(".o_pivot table tbody tr");
    return Date.now() - start;
};
L.run([
    ["476", "Work Orders Analysis: pivot, graph and list", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        const [product] = await admin.rpc("product.product", "create", [[{ name: `Seal ${L.RUN}`, list_price: 5 }]]);
        await admin.rpc("pan.fsm.material", "create", [[{ order_id: await s.order(), product_id: product }]]);
        for (let b = 0; b < LOAD / 1000; b++) {
            const ids = await admin.rpc("fsm.order", "create", [Array.from({ length: 1000 }, (_, i) => ({
                location_id: s.location, pan_title: `Many ${b}-${i}`, person_id: i % 2 ? s.tess : s.otto,
                scheduled_date_start: L.hours(-24 * (i % 700)), scheduled_duration: 1 + (i % 3),
            }))], { context: { tracking_disable: true } });
            await admin.rpc("fsm.order", "write", [ids, { pan_duration: 2 }]);
            await admin.rpc("pan.fsm.material", "create", [ids.map((id) => ({ order_id: id, product_id: product }))]);
        }
        const ms = await report(admin);
        await shot(admin, "476-pivot");
        const pivot = await admin.locator("div.o_pivot").innerText();
        let start = Date.now();
        await admin.click(".o_switch_view.o_graph");
        await admin.waitForSelector(".o_graph_renderer canvas");
        const graph = Date.now() - start;
        await admin.waitForTimeout(1200);
        await shot(admin, "476-graph");
        start = Date.now();
        await admin.click(".o_switch_view.o_list");
        await admin.waitForSelector(".o_data_row");
        const list = Date.now() - start;
        await shot(admin, "476-list");
        await admin.locator(".o_data_row td[name=person_id]").first().click();
        await admin.waitForSelector("div[name=pan_title]");
        ok(pivot.includes("Tess Technician") && Math.max(ms, graph, list) < LIMIT && !admin.errors.length,
            `pivot ${ms} ms, graph ${graph} ms, list ${list} ms ${admin.errors}`);
    }],
    ["477", "A technician has no report", async (ok) => {
        const tess = await L.login("tess", { phone: true });
        const refused = await tess.rpc("pan.fsm.report", "search_count", [[]]).then(() => false, () => true);
        ok(refused);
    }],
]);
