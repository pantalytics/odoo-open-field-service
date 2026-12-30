// The planner's day at a desk.
const L = require("./lib.cjs");
let admin, s, pia;
const ORDERS = "action-fieldservice.action_fsm_operation_order";
const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 300)))
        if (await fn()) return true;
    return false;
};
const pick = async (page, field, text) => {
    await page.locator(`div[name=${field}] input`).first().fill(text);
    await page.locator(".o-autocomplete--dropdown-item", { hasText: text }).first().click();
};
const calendar = async (page) => {
    await page.open(ORDERS);
    await page.click(".o_switch_view.o_calendar");
    await page.waitForSelector(".fc-timegrid");
    await page.waitForTimeout(1000);
};
// A time today that nothing else in this run uses, in the planner's own zone (Amsterdam).
const at = (hour) => {
    const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Amsterdam" }).format(new Date());
    const guess = new Date(`${day}T${String(hour).padStart(2, "0")}:00:00Z`);
    const there = +new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Amsterdam", hour: "2-digit", hourCycle: "h23" }).format(guess);
    return L.utc(new Date(+guess - (there - hour) * 3600e3));
};

L.run([
    ["P01", "a new order on the form gets a number and is Scheduled", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        pia = await L.login("pia");
        await pia.open(`${ORDERS}/new`);
        await pia.locator("div[name=pan_title] input").fill(`New ${L.RUN}`);
        await pick(pia, "pan_customer_id", `Bakery ${L.RUN}`);
        await pick(pia, "person_id", "Tess Technician");
        await pia.locator("div[name=scheduled_date_start] input, div[name=scheduled_date_start] button").first().click();
        await pia.keyboard.press("Enter");
        await pia.locator("div[name=scheduled_date_start] input").fill("12/24/2030 09:00:00 AM").catch(() => {});
        await pia.keyboard.press("Tab");
        await pia.click(".o_form_button_save");
        await pia.waitForTimeout(1500);
        const [r] = await admin.rpc("fsm.order", "search_read", [[["pan_title", "=", `New ${L.RUN}`]], ["name", "stage_id", "scheduled_date_start", "date_start"]]);
        ok(r && /^FO/.test(r.name) && r.stage_id[1] === "Scheduled" && !r.date_start, JSON.stringify(r));
    }],
    ["P02", "a click in the calendar opens the order with the time, and it gets a number", async (ok) => {
        await calendar(pia);
        await pia.locator('.fc-timegrid-slot-lane[data-time="06:00:00"]').scrollIntoViewIfNeeded();
        await pia.locator('.fc-timegrid-slot-lane[data-time="06:00:00"]').click();
        await pia.waitForSelector(".o_form_view div[name=pan_title] input");
        await pia.locator("div[name=pan_title] input").fill(`Calendar ${L.RUN}`);
        await pick(pia, "pan_customer_id", `Bakery ${L.RUN}`);
        await pia.locator(".modal .o_form_button_save, .o_form_button_save").first().click();
        let r;
        await until(async () => ([r] = await admin.rpc("fsm.order", "search_read", [[["pan_title", "=", `Calendar ${L.RUN}`]], ["name", "scheduled_date_start", "scheduled_duration"]])).length);
        ok(r && /^FO/.test(r.name) && r.scheduled_date_start, JSON.stringify(r));
    }],
    ["P03", "drag in the calendar: another time, as long as it was", async (ok) => {
        const id = await s.order({ pan_title: `Drag ${L.RUN}`, person_id: false, scheduled_date_start: at(9), scheduled_duration: 2 });
        const before = await s.read(id, ["name", "scheduled_date_start", "scheduled_date_end"]);
        await calendar(pia);
        const event = pia.locator(`.fc-event[data-event-id="${id}"]`).first();
        await event.scrollIntoViewIfNeeded();
        const box = await event.boundingBox();
        const slot = await pia.locator('.fc-timegrid-slot-lane[data-time="09:00:00"]').boundingBox();
        const later = await pia.locator('.fc-timegrid-slot-lane[data-time="12:00:00"]').boundingBox();
        await pia.mouse.move(box.x + box.width / 2, box.y + 8);
        await pia.mouse.down();
        await pia.mouse.move(box.x + box.width / 2, box.y + 30, { steps: 5 });
        await pia.mouse.move(box.x + box.width / 2, box.y + 8 + later.y - slot.y, { steps: 10 });
        await pia.mouse.up();
        let after;
        await until(async () => (after = await s.read(id, ["scheduled_date_start", "scheduled_date_end", "scheduled_duration"])).scheduled_date_start !== before.scheduled_date_start);
        ok(new Date(after.scheduled_date_end) - new Date(after.scheduled_date_start) === 7200e3 && after.scheduled_date_start !== before.scheduled_date_start, JSON.stringify(after));
        await admin.rpc("fsm.order", "action_cancel", [[id]]);
    }],
    ["P04", "double booked: the form warns before it is saved", async (ok) => {
        const first = await s.order({ pan_title: `Busy ${L.RUN}`, scheduled_date_start: at(20), scheduled_duration: 2 });
        const id = await s.order({ pan_title: `Clash ${L.RUN}`, person_id: false, scheduled_date_start: at(21), scheduled_duration: 1 });
        await pia.open(`${ORDERS}/${id}`);
        ok(!(await pia.locator(".alert-warning:visible").count()), "nothing yet");
        await pick(pia, "person_id", "Tess Technician");
        await pia.waitForSelector(".alert-warning:visible");
        const text = await pia.locator(".alert-warning:visible").innerText();
        ok(text.includes("Tess Technician is also planned on") && text.includes(`Busy ${L.RUN}`), text);
        await pia.click(".o_form_button_cancel");
        for (const o of [first, id]) await admin.rpc("fsm.order", "action_cancel", [[o]]);
    }],
    ["P05", "given to somebody else while the technician works", async (ok) => {
        const tess = await L.login("tess", { phone: true });
        for (const o of await admin.rpc("fsm.order", "search", [[["pan_timer_running", "=", true]]])) await admin.rpc("fsm.order", "action_cancel", [[o]]);
        const id = await s.order({ pan_title: `Reassign ${L.RUN}` });
        await tess.rpc("fsm.order", "pan_action_start", [[id]]);
        await pia.open(`${ORDERS}/${id}`);
        await pick(pia, "person_id", "Otto Other");
        await pia.click(".o_form_button_save");
        await until(async () => !(await s.read(id, ["pan_timer_running"])).pan_timer_running);
        const r = await s.read(id, ["pan_timer_running", "person_id"]);
        const told = await tess.rpc("mail.message", "search_count", [[["res_id", "=", id], ["model", "=", "fsm.order"], ["body", "ilike", "took you off"]]]);
        ok(!r.pan_timer_running && r.person_id[1] === "Otto Other" && told === 1, `${JSON.stringify(r)} messages ${told}`);
        await tess.context().close();
    }],
    ["P06", "the board: Done by dragging is refused, the order stays", async (ok) => {
        const id = await s.order({ pan_title: `Board ${L.RUN}` });
        const done = (await admin.rpc("fsm.stage", "search", [[["name", "=", "Done"]]]))[0];
        const refused = await pia.rpc("fsm.order", "web_save", [[id], { stage_id: done }], { specification: {} }).then(() => false, (e) => String(e));
        ok(refused && (await s.read(id, ["stage_id"])).stage_id[1] === "Scheduled", refused);
        await pia.open("action-fieldservice.action_fsm_dash_order");
        ok(await pia.locator(".o_kanban_record", { hasText: `Board ${L.RUN}` }).count(), "still on the board");
    }],
    ["P07", "what is left to invoice, and what has no time, is a filter away", async (ok) => {
        const billed = await s.order({ pan_title: `Hours ${L.RUN}` });
        await admin.rpc("fsm.order", "write", [[billed], { pan_duration: 1.5 }]);
        const empty = await s.order({ pan_title: `Empty ${L.RUN}` });
        for (const o of [billed, empty]) await admin.rpc("fsm.order", "action_complete", [[o]]);
        const shown = async (filter) => {
            await pia.open(ORDERS);
            await pia.locator(".o_searchview_dropdown_toggler").click();
            await pia.locator(".o_filter_menu .o_menu_item", { hasText: new RegExp(`^${filter}$`) }).click();
            await pia.locator(".o_searchview_facet", { hasText: filter }).waitFor();
            await pia.locator(".o_searchview_dropdown_toggler").click();
            await pia.locator(".o_searchview_input").click();
            await pia.locator(".o_searchview_input").pressSequentially(L.RUN);
            await pia.waitForTimeout(500);
            await pia.keyboard.press("Enter");
            await pia.locator(".o_searchview_facet", { hasText: L.RUN }).waitFor();
            await pia.waitForTimeout(1500);
            return (await pia.locator(".o_list_view").innerText());
        };
        const left = await shown("To invoice"), none = await shown("Done without time");
        ok(left.includes(`Hours ${L.RUN}`) && !left.includes(`Empty ${L.RUN}`), "To invoice");
        ok(none.includes(`Empty ${L.RUN}`) && !none.includes(`Hours ${L.RUN}`), "Done without time");
    }],
    ["P08", "two quick clicks on Create invoice, with material: one invoice", async (ok) => {
        const rate = (await admin.rpc("ir.model.data", "search_read", [[["module", "=", "pan_field_service"], ["name", "=", "product_field_service_hour"]], ["res_id"]]))[0].res_id;
        await admin.rpc("product.product", "write", [[rate], { list_price: 80 }]);
        const [part] = await admin.rpc("product.product", "create", [[{ name: `Seal ${L.RUN}`, type: "consu", list_price: 5 }]]);
        const id = await s.order({ pan_title: `Bill ${L.RUN}`, pan_material_ids: [[0, 0, { product_id: part, quantity: 3 }]] });
        await admin.rpc("fsm.order", "write", [[id], { pan_duration: 2 }]);
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        await admin.open(`${ORDERS}/${id}`);
        await admin.locator("button[name=pan_action_create_invoice]").dblclick();
        await admin.waitForSelector(".o_form_view div[name=invoice_line_ids]");
        await admin.waitForTimeout(1500);
        const r = await s.read(id, ["invoice_count", "invoice_lines", "pan_to_invoice"]);
        const lines = await admin.rpc("account.move.line", "read", [r.invoice_lines, ["quantity", "price_subtotal"]]);
        ok(r.invoice_count === 1 && !r.pan_to_invoice && lines.reduce((t, l) => t + l.price_subtotal, 0) === 175, JSON.stringify(lines));
    }],
    ["P09", "from a contact without an address: the order opens and says so", async (ok) => {
        const [p] = await admin.rpc("res.partner", "create", [[{ name: `Nowhere ${L.RUN}` }]]);
        await admin.open(`contacts/${p}`);
        await admin.locator(".o_cp_action_menus button, .o_control_panel .fa-cog").first().click();
        await admin.getByText("New work order").click();
        await admin.waitForSelector(".alert-warning:visible");
        ok((await admin.locator(".alert-warning:visible").innerText()).includes("has no address"));
        await admin.click(".o_form_button_cancel");
    }],
    ["P10", "from a helpdesk ticket, with a link back on the ticket", async (ok) => {
        const [t] = await admin.rpc("helpdesk.ticket", "create", [[{ name: `Leak ${L.RUN}`, description: "<p>Water</p>", partner_id: s.customer }]]);
        await admin.open(`action-helpdesk_mgmt.helpdesk_ticket_action/${t}`);
        await admin.click("button[name=pan_action_create_work_order]");
        await admin.waitForSelector("div[name=pan_ticket_id]");
        ok((await admin.locator("div[name=pan_ticket_id]").innerText()) !== "", "the order names the ticket");
        await admin.open(`action-helpdesk_mgmt.helpdesk_ticket_action/${t}`);
        ok((await admin.locator("button[name=pan_action_view_work_orders]").innerText()).includes("1"), "the ticket shows the order");
        const [o] = await admin.rpc("fsm.order", "search_read", [[["pan_title", "=", `Leak ${L.RUN}`]], ["name", "description"]]);
        const [m] = await admin.rpc("mail.message", "search_read", [[["model", "=", "helpdesk.ticket"], ["res_id", "=", t], ["body", "ilike", "Work order"]], ["body"]]);
        ok(o && o.description.includes("Water") && m.body.includes(`data-oe-id="${o.id}"`) , m?.body);
    }],
    ["P17", "one ticket in two tabs: one order, and a second on purpose", async (ok) => {
        const [t] = await admin.rpc("helpdesk.ticket", "create", [[{ name: `Tabs ${L.RUN}`, partner_id: s.customer, description: "Two tabs" }]]);
        const press = async (page) => {
            await page.click("button[name=pan_action_create_work_order]");
            await page.waitForSelector("div[name=pan_ticket_id]");
        };
        const count = () => admin.rpc("fsm.order", "search_count", [[["pan_title", "=", `Tabs ${L.RUN}`]]]);
        const other = await L.login("admin");
        for (const page of [admin, other]) await page.open(`action-helpdesk_mgmt.helpdesk_ticket_action/${t}`);
        await Promise.all([press(admin), press(other)]);
        ok((await count()) === 1 && admin.url() === other.url(), "together");
        await admin.open(`action-helpdesk_mgmt.helpdesk_ticket_action/${t}`);
        await press(admin);
        ok((await count()) === 2, "on purpose");
    }],
    ["P11", "a technician who was archived keeps the order readable", async (ok) => {
        const [w] = await admin.rpc("fsm.person", "create", [[{ name: `Gone ${L.RUN}` }]]);
        const id = await s.order({ pan_title: `Orphan ${L.RUN}`, person_id: w });
        await admin.rpc("fsm.person", "write", [[w], { active: false }]);
        await pia.open(`${ORDERS}/${id}`);
        ok((await pia.locator("div[name=person_id]").innerText().catch(() => "")) !== null && !(await pia.locator(".o_error_dialog").count()));
    }],
    ["P13", "no sales tax on the hours: asked first, then set", async (ok) => {
        const [{ res_id: rate }] = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "pan_field_service"], ["name", "=", "product_field_service_hour"]], ["res_id"]]);
        const [{ taxes_id: before }] = await admin.rpc("product.product", "read", [[rate], ["taxes_id"]]);
        await admin.rpc("product.product", "write", [[rate], { list_price: 80, taxes_id: [[6, 0, []]] }]);
        const id = await s.order({ pan_title: `Tax ${L.RUN}` });
        await admin.rpc("fsm.order", "write", [[id], { pan_duration: 1 }]);
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        await admin.open(`${ORDERS}/${id}`);
        await admin.click("button[name=pan_action_create_invoice]");
        await admin.waitForSelector(".modal button[name=action_set_tax]");
        ok((await admin.locator(".modal div[name=product_ids]").innerText()).includes("Field service work"), "names the work");
        ok((await s.read(id, ["invoice_count"])).invoice_count === 0, "no invoice yet");
        await admin.click(".modal button[name=action_set_tax]");
        await admin.waitForSelector(".o_form_view div[name=taxes_id]");
        ok(true, "opens the product");
        await admin.open(`${ORDERS}/${id}`);
        await admin.click("button[name=pan_action_create_invoice]");
        await admin.click(".modal button[name=action_without_tax]");
        await admin.waitForSelector(".o_form_view div[name=invoice_line_ids]");
        ok((await s.read(id, ["invoice_count"])).invoice_count === 1, "Invoice without tax makes it");
        await admin.rpc("product.product", "write", [[rate], { taxes_id: [[6, 0, before]] }]);
    }],
    ["P14", "a customer without a location, and one with two", async (ok) => {
        const [c] = await admin.rpc("res.partner", "create", [[{ name: `Newcomer ${L.RUN}`, is_company: true, city: "Utrecht" }]]);
        await pia.open(`${ORDERS}/new`);
        await pick(pia, "pan_customer_id", `Newcomer ${L.RUN}`);
        await pia.click(".o_form_button_save");
        const made = () => admin.rpc("fsm.location", "search_read", [[["owner_id", "=", c]], ["partner_id"]]);
        await until(async () => (await made()).length);
        const [l] = await made();
        const named = await admin.rpc("res.partner", "search_count", [[["name", "ilike", `Newcomer ${L.RUN}`]]]);
        ok(l?.partner_id[0] === c && named === 1, `one contact, ${JSON.stringify(l)}`);
        await admin.rpc("fsm.location", "create", [[{ name: `Second site ${L.RUN}`, owner_id: c }]]);
        await pia.open(`${ORDERS}/new`);
        await pick(pia, "pan_customer_id", `Newcomer ${L.RUN}`);
        await pia.waitForSelector("div[name=location_id].o_required_modifier");
        ok((await pia.locator("div[name=location_id] input").inputValue()) === "", "of two none is filled in");
        await pick(pia, "location_id", `Second site ${L.RUN}`);
        ok((await pia.locator("div[name=pan_customer_id] input").inputValue()).includes("Newcomer"), "the customer stays");
        await pia.click(".o_form_button_cancel");
    }],
    ["P15", "a bookkeeper without rights in Field Service invoices a Done order", async (ok) => {
        const [{ res_id: group }] = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "account"], ["name", "=", "group_account_invoice"]], ["res_id"]]);
        if (!(await admin.rpc("res.users", "search_count", [[["login", "=", "bob"]]])))
            await admin.rpc("res.users", "create", [[{ login: "bob", name: "Bob Bookkeeper", password: "bob", email: "bob@example.com", group_ids: [[6, 0, [group]]] }]]);
        const id = await s.order({ pan_title: `Books ${L.RUN}`, scheduled_date_start: false });
        await admin.rpc("fsm.order", "write", [[id], { pan_duration: 1 }]);
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        const bob = await L.login("bob");
        await bob.open("action-pan_field_service.action_work_orders_invoice");
        await bob.locator(".o_data_row", { hasText: `Books ${L.RUN}` }).locator("td[name=pan_title]").click();
        await bob.click("button[name=pan_action_create_invoice]");
        await bob.waitForSelector(".modal button[name=action_without_tax], .o_form_view div[name=invoice_line_ids]");
        if (await bob.locator(".modal").count()) await bob.click(".modal button[name=action_without_tax]");
        await bob.waitForSelector(".o_form_view div[name=invoice_line_ids]");
        ok((await s.read(id, ["invoice_count"])).invoice_count === 1 && !bob.errors.length, bob.errors.join(" "));
    }],
    ["P16", "Field Service opens on the overview, My work today is in the menu", async (ok) => {
        await pia.click(".o_navbar_apps_menu button");
        await pia.locator(".o_app", { hasText: "Field Service" }).click();
        await pia.waitForSelector(".o_action_manager .o_kanban_view, .o_action_manager .o_list_view");
        ok(!(await pia.locator(".o_pan_fsm_today").count()), "the overview");
        await pia.locator(".o_menu_sections button", { hasText: "Operations" }).click();
        await pia.locator(".o-dropdown--menu .dropdown-item", { hasText: "My work today" }).click();
        ok(await pia.waitForSelector(".o_pan_fsm_today").then(() => true, () => false), "My work today");
    }],
    ["P12", "no script errors on the way", async (ok) => ok(!pia.errors.length && !admin.errors.length, [...pia.errors, ...admin.errors].join(" "))],
]);
