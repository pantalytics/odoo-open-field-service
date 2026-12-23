// 2000 orders in one month: does the planner still get somewhere?
const L = require("./lib.cjs");
let admin, s;
const LIMIT = Number(process.env.LIMIT_MS || 8000);
const timed = async (page, path, ready, before) => {
    await page.open(path);
    const start = Date.now();
    await before?.();
    await page.waitForSelector(ready, { timeout: 60000 });
    return Date.now() - start;
};
L.run([
    ["L01", "makes 2000 orders", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        for (let b = 0; b < 8; b++) {
            const ids = await admin.rpc("fsm.order", "create", [Array.from({ length: 250 }, (_, i) => ({
                location_id: s.location, pan_title: `Load ${b * 250 + i}`, person_id: i % 2 ? s.tess : s.otto,
                scheduled_date_start: L.hours(((b * 250 + i) % 600) - 300), scheduled_duration: 1,
            }))], { context: { tracking_disable: true } });
            if (b < 4) {
                await admin.rpc("fsm.order", "write", [ids, { pan_duration: 1 }]);
                for (const id of ids.slice(0, 100)) await admin.rpc("fsm.order", "action_complete", [[id]]);
            }
        }
        ok((await admin.rpc("fsm.order", "search_count", [[["pan_title", "like", "Load "]]])) >= 2000);
    }],
    ["L02", "the calendar of a month", async (ok) => {
        const orders = "action-fieldservice.action_fsm_operation_order";
        const ms = await timed(admin, orders, ".fc-event", () => admin.click(".o_switch_view.o_calendar"));
        await admin.locator(".o_calendar_header .scale_button_selection, .o_view_scale_selector button").first().click();
        const start = Date.now();
        await admin.locator(".o-dropdown--menu .dropdown-item", { hasText: "Month" }).click();
        await admin.waitForSelector(".fc-dayGridMonth-view .fc-event", { timeout: 60000 });
        ok(ms < LIMIT && Date.now() - start < LIMIT, `week ${ms} ms, month ${Date.now() - start} ms`);
    }],
    ["L03", "the board", async (ok) => {
        const start = Date.now();
        await admin.goto(`${L.U}/odoo/action-fieldservice.action_fsm_dash_order`);
        await admin.waitForSelector(".o_kanban_record");
        ok(Date.now() - start < LIMIT, `${Date.now() - start} ms`);
    }],
    ["L04", "To invoice over all of them", async (ok) => {
        const start = Date.now();
        const n = await admin.rpc("fsm.order", "search_count", [[["pan_to_invoice", "=", true]]]);
        ok(n >= 400 && Date.now() - start < LIMIT, `${n} in ${Date.now() - start} ms`);
    }],
    ["L05", "My work today on a phone", async (ok) => {
        const start = Date.now();
        const tess = await L.login("tess", { phone: true });
        await tess.waitForSelector(".o_kanban_record");
        ok(Date.now() - start < LIMIT, `${Date.now() - start} ms from the sign in page`);
    }],
]);
