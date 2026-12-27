// A customer books online, and there is a work order. With pan_field_service_appointment.
const { chromium } = require("playwright");
const L = require("./lib.cjs");
let admin, s, pia, tess, kind, booking;
const TYPE = "action-pan_appointments.type_action";
const BOOKINGS = "action-pan_appointments.booking_action";
const ORDERS = "action-fieldservice.action_fsm_operation_order";
const shot = async (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/appointment-${name}.png` });
const settle = (page) => page.waitForLoadState("networkidle", { timeout: 3000 }).catch(() => {});
const pick = async (page, field, text) => {
    await page.locator(`div[name=${field}] input`).first().fill(text);
    await page.locator(".o-autocomplete--dropdown-item", { hasText: text }).first().click();
};
const wide = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const one = async (model, id, fields) => (await admin.rpc(model, "read", [[id], fields]))[0];

L.run([
    ["A01", "Create Work Orders on an appointment type", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        const [group] = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "pan_appointments"], ["name", "=", "group_manager"]], ["res_id"]]);
        await admin.rpc("res.users", "write", [[s.users.pia], { group_ids: [[4, group.res_id]] }]);
        await admin.rpc("fsm.order.type", "create", [[{ name: `Repair ${L.RUN}` }]]);
        [kind] = await admin.rpc("pan.appointment.type", "create", [[{
            name: `Boiler check ${L.RUN}`, is_published: true, tz: "Europe/Amsterdam", respect_working_hours: false,
            user_id: s.users.pia, user_ids: [[6, 0, [s.users.tess]]],
            slot_ids: [1, 2, 3, 4, 5, 6, 7].map((day) => [0, 0, { weekday: String(day), start_hour: 0, end_hour: 24 }]),
            question_ids: [[0, 0, { name: "Which boiler?", question_type: "char" }]],
        }]]);
        pia = await L.login("pia");
        await pia.open(`${TYPE}/${kind}`);
        await pia.click(".o_notebook .nav-link:has-text('Booking')");
        ok(!(await pia.locator("div[name=work_order_type_id]").count()), "nothing more until it is on");
        await pia.check("[name=create_work_order] input");
        await pick(pia, "work_order_type_id", `Repair ${L.RUN}`);
        await pia.locator("[name=create_work_order]").scrollIntoViewIfNeeded();
        await shot(pia, "1-type");
        await pia.click(".o_form_button_save");
        await settle(pia);
        ok((await one("pan.appointment.type", kind, ["create_work_order"])).create_work_order);
        ok(!pia.errors.length, pia.errors.join());
    }],
    ["A02", "a visitor books, and the order is there with the details", async (ok) => {
        const browser = await chromium.launch();
        const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
        await page.goto(`${L.U}/appointments/${kind}`);
        await page.locator(".o_pan_times .btn").last().click();
        await page.waitForSelector(".o_pan_form");
        await page.fill("#name", `Kim ${L.RUN}`);
        await page.fill("#email", `kim-${L.RUN}@example.com`);
        await page.locator(".o_pan_form [name^=question]").first().fill("The old one in the attic");
        await page.click(".o_pan_form button[type=submit]");
        await page.waitForSelector("h1:has-text('Booked')");
        await browser.close();
        const [found] = await admin.rpc("pan.appointment.booking", "search_read", [[["type_id", "=", kind]], ["work_order_id", "start"]]);
        booking = found;
        const order = await one("fsm.order", booking.work_order_id[0], ["person_id", "scheduled_date_start", "type", "description", "pan_title"]);
        ok(order.person_id[0] === s.tess && order.scheduled_date_start === booking.start, JSON.stringify(order));
        ok(order.type[1] === `Repair ${L.RUN}` && order.description.includes("in the attic"));
    }],
    ["A03", "from the booking to the order and back, wide and on a phone", async (ok) => {
        const phone = await L.login("pia", { phone: true });
        for (const [page, name] of [[pia, "1440"], [phone, "390"]]) {
            const press = async (what) => {
                const button = page.locator(`button[name=${what}]`);
                if (!(await button.isVisible().catch(() => false))) await page.locator(".o_button_more, .o-form-buttonbox .dropdown-toggle").first().click();
                await button.click();
            };
            await page.open(`${BOOKINGS}/${booking.id}`);
            // OdooBot says hello over the whole phone.
            if (name === "390") await page.locator(".o-mail-ChatWindow button[title*=Close]").first().click({ timeout: 4000 }).catch(() => {});
            await page.waitForSelector(".o-form-buttonbox, .o_control_panel");
            await shot(page, `2-booking-${name}`);
            await press("action_work_order");
            await page.waitForSelector("div[name=pan_title]");
            await settle(page);
            await shot(page, `3-order-${name}`);
            ok(await wide(page), `${name}: nothing falls off`);
            await press("action_pan_booking");
            await page.waitForSelector(".o_form_view div[name=type_id]");
            ok(!page.errors.length, page.errors.join());
        }
        await phone.context().close();
    }],
    ["A04", "the technician sees the order on the phone", async (ok) => {
        tess = await L.login("tess", { phone: true });
        await tess.open(`action-pan_field_service.action_my_work_window/${booking.work_order_id[0]}`);
        await tess.waitForSelector(".o_form_view");
        await settle(tess);
        await shot(tess, "4-technician-390");
        ok((await tess.innerText(".o_form_view")).includes("in the attic"));
        ok(!tess.errors.length, tess.errors.join());
    }],
    ["A05", "the planner moves the order: the booking follows", async (ok) => {
        await pia.open(`${ORDERS}/${booking.work_order_id[0]}`);
        await pia.locator("div[name=scheduled_date_start] input, div[name=scheduled_date_start] button").first().click();
        await pia.locator("div[name=scheduled_date_start] input").fill("01/31/2030 09:00:00 AM");
        await pia.keyboard.press("Enter");
        await pia.keyboard.press("Escape");
        await pia.click(".o_form_button_save");
        await pia.waitForSelector(".o_form_button_save", { state: "hidden" });
        await shot(pia, "5-moved");
        const now = await one("pan.appointment.booking", booking.id, ["start", "stop"]);
        ok(now.start === "2030-01-31 08:00:00", JSON.stringify(now));
        const free = await one("fsm.order", booking.work_order_id[0], ["pan_appointment_news"]);
        ok(!free.pan_appointment_news, "Field Service has nothing to mail");
    }],
    ["A07", "New in All Orders opens an empty form", async (ok) => {
        await pia.open(`${ORDERS}/new`);
        await pia.waitForSelector(".o_form_view div[name=pan_title]");
        await settle(pia);
        ok(!(await pia.locator(".modal").count()) && !pia.errors.length, pia.errors.join());
    }],
    ["A06", "the booking is cancelled: the order too", async (ok) => {
        await pia.open(`${BOOKINGS}/${booking.id}`);
        await pia.click(".o_form_statusbar button:has-text('Cancel')");
        if (await pia.waitForSelector(".modal .btn-primary", { timeout: 3000 }).catch(() => null)) await pia.click(".modal .btn-primary");
        await settle(pia);
        const order = await one("fsm.order", booking.work_order_id[0], ["stage_id"]);
        ok(/Cancel/.test(order.stage_id[1]), order.stage_id[1]);
        await pia.open(`${ORDERS}/${booking.work_order_id[0]}`);
        await shot(pia, "6-cancelled");
        ok(!pia.errors.length, pia.errors.join());
    }],
]);
