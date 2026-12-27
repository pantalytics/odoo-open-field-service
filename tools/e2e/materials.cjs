// Materials from the catalog, their numbers and prices. SHOTS=folder keeps pictures.
const L = require("./lib.cjs");
let admin, s, tess, stock;
const products = {};

const until = async (fn, ms = 15000) => {
    for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 200)))
        if (await fn()) return true;
    return false;
};
const shot = async (page, name) => {
    if (process.env.SHOTS) {
        await page.waitForTimeout(400);
        await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
    }
};
const openPhone = async (id) => {
    await tess.goto(`${L.U}/odoo/action-pan_field_service.action_my_work/${id}`);
    await tess.waitForSelector(".o_form_view h1");
};
const catalog = async (page, click) => {
    const button = page.locator("button[name=pan_action_add_products]:visible");
    await button.scrollIntoViewIfNeeded();
    await (click ? button.click() : button.tap());
    await page.waitForSelector(".o-kanban-button-back");
    await page.locator(".o_kanban_record:not(.o_kanban_ghost)").first().waitFor();
};
const search = async (page, name) => {
    if (!(await page.locator(".o_searchview_input:visible").count()))
        await page.locator(".o_control_panel button:has(.oi-search):visible, .o_control_panel button:has(.fa-search):visible").first().click();
    await page.locator(".o_searchview_input").fill(name);
    await page.locator(".o_searchview_autocomplete .o-dropdown-item").first().waitFor();
    await page.keyboard.press("Enter");
    await until(async () => (await page.locator(".o_kanban_record:not(.o_kanban_ghost)").count()) === 1);
};
const card = (page, name) => page.locator(".o_kanban_record", { hasText: name });
const lines = (id) => admin.rpc("pan.fsm.material", "search_read", [[["order_id", "=", id]], ["product_id", "quantity", "lot_name", "price_unit", "discount"]]);
const count = async (id) => (await lines(id)).reduce((n, li) => n + li.quantity, 0);

L.run([
    ["460", "Products for the scenarios", async (ok) => {
        admin = await L.login("admin");
        s = await L.setup(admin);
        tess = await L.login("tess", { phone: true });
        // Odoo asks before it runs a server action from a link, and My work is one.
        const mine = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "pan_field_service"], ["model", "=", "ir.actions.server"]], ["res_id"]]);
        await tess.evaluate(([key, ids]) => localStorage.setItem(key, ids), [
            `web.server_actions_without_confirmation_${s.users.tess}`, JSON.stringify(mine.map((r) => r.res_id))]);
        stock = !!(await admin.rpc("ir.model", "search_count", [[["model", "=", "stock.quant"]]]));
        for (const [key, vals] of Object.entries({
            pump: { list_price: 120, ...(stock && { is_storable: true }) },
            boiler: { list_price: 900, ...(stock && { is_storable: true, tracking: "serial" }) },
        })) {
            const name = `${key[0].toUpperCase()}${key.slice(1)} ${L.RUN}`;
            const [id] = await admin.rpc("product.product", "create", [[{ name, type: "consu", ...vals }]]);
            products[key] = { id, name };
        }
        if (stock) {
            const [house] = await admin.rpc("stock.warehouse", "search_read", [[], ["lot_stock_id"]], { limit: 1 });
            const put = async (vals) => admin.rpc("stock.quant", "action_apply_inventory", [await admin.rpc("stock.quant", "create", [[{ location_id: house.lot_stock_id[0], ...vals }]], { context: { inventory_mode: true } })]);
            await put({ product_id: products.pump.id, inventory_quantity: 7 });
            for (const n of ["SN-1", "SN-2", "SN-3"]) {
                const [lot] = await admin.rpc("stock.lot", "create", [[{ name: `${n}-${L.RUN}`, product_id: products.boiler.id }]]);
                await put({ product_id: products.boiler.id, lot_id: lot, inventory_quantity: 1 });
            }
        }
        ok(products.boiler.id);
    }],
    ["461", "Catalog on the phone: search, + twice, back, and the number is on the order", async (ok) => {
        const id = await s.order();
        await openPhone(id);
        await shot(tess, "461-form-before");
        await catalog(tess);
        await shot(tess, "461-catalog");
        await search(tess, products.pump.name);
        const mine = card(tess, products.pump.name);
        await mine.locator("button", { hasText: "Add" }).tap();
        await mine.locator("button:has(.fa-plus)").tap();
        await mine.locator("button:has(.fa-plus)").tap();
        await shot(tess, "461-added");
        const text = await mine.innerText();
        // Straight back: what was pressed last is there.
        await tess.locator(".o-kanban-button-back").tap();
        await tess.waitForSelector(".o_form_view h1");
        const on = await until(async () => /3/.test(await tess.locator("div[name=pan_material_ids] td[name=quantity]").first().innerText().catch(() => "")));
        await tess.locator("div[name=pan_material_ids]").scrollIntoViewIfNeeded();
        await shot(tess, "461-form-after");
        ok(on && (await count(id)) === 3 && !/120/.test(text) && !tess.errors.length, `${await count(id)} ${text.replace(/\n/g, " ")} ${tess.errors}`);
    }],
    ["462", "A press without a connection does not count, and pressing again does", async (ok) => {
        const id = await s.order();
        await openPhone(id);
        await catalog(tess);
        await search(tess, products.pump.name);
        const mine = card(tess, products.pump.name);
        await tess.context().setOffline(true);
        await mine.locator("button", { hasText: "Add" }).tap();
        const said = await tess.locator(".o_notification", { hasText: "Not saved" }).first().waitFor({ timeout: 8000 }).then(() => true, () => false);
        await shot(tess, "462-offline");
        const back = await until(async () => await mine.locator("button", { hasText: "Add" }).count());
        await tess.context().setOffline(false);
        await mine.locator("button", { hasText: "Add" }).tap();
        const on = await until(async () => (await count(id)) === 1);
        ok(said && back && on, `${said} ${back} ${await count(id)}`);
    }],
    ["463", "An answer that got lost: pressing on counts once", async (ok) => {
        const id = await s.order();
        await openPhone(id);
        await catalog(tess);
        await search(tess, products.pump.name);
        const mine = card(tess, products.pump.name);
        const path = "**/product/catalog/update_order_line_info*";
        await tess.route(path, async (route) => { await route.fetch(); await route.abort(); }, { times: 1 });
        await mine.locator("button", { hasText: "Add" }).tap();
        await until(async () => (await count(id)) === 1);
        await until(async () => await mine.locator("button", { hasText: "Add" }).count());
        await tess.unroute(path);
        await mine.locator("button", { hasText: "Add" }).tap();
        await tess.waitForTimeout(1500);
        ok((await count(id)) === 1, `${await count(id)}`);
    }],
    ["464", "The office added one meanwhile: nothing changes, and the screen says so", async (ok) => {
        const id = await s.order();
        await openPhone(id);
        await catalog(tess);
        await search(tess, products.pump.name);
        await admin.rpc("pan.fsm.material", "create", [[{ order_id: id, product_id: products.pump.id, quantity: 4 }]]);
        const mine = card(tess, products.pump.name);
        await mine.locator("button", { hasText: "Add" }).tap();
        const said = await tess.locator(".o_notification", { hasText: "Somebody changed" }).first().waitFor({ timeout: 8000 }).then(() => true, () => false);
        const shows = await until(async () => (await mine.locator("input").inputValue()) === "4");
        await shot(tess, "464-meanwhile");
        ok(said && shows && (await count(id)) === 4, `${said} ${shows} ${await count(id)}`);
    }],
    ["465", "Serial numbers on the phone: one scanned, one picked, and those leave the stock", async (ok) => {
        if (!stock) return ok(true, "no Inventory");
        const id = await s.order();
        await openPhone(id);
        await catalog(tess);
        await search(tess, products.boiler.name);
        const mine = card(tess, products.boiler.name);
        await mine.locator("button", { hasText: "Add" }).tap();
        await mine.locator("button:has(.fa-plus)").tap();
        await tess.locator(".o-kanban-button-back").tap();
        await tess.waitForSelector("div[name=pan_material_ids] .o_data_row >> nth=1");
        await tess.locator("div[name=pan_material_ids] .o_data_row").first().locator("td[name=lot_name]").tap();
        const picked = await until(async () => (await tess.locator("datalist option").count()) === 3, 5000);
        for (const [i, n] of ["SN-2", "SN-3"].entries()) {
            // The scanner is a keyboard: the number and Enter, and it is on the next line.
            await until(() => tess.evaluate((nr) => {
                const row = document.activeElement.closest("td[name=lot_name]")?.closest(".o_data_row");
                return !!row && [...document.querySelectorAll(".o_data_row")].indexOf(row) === nr;
            }, i));
            await tess.keyboard.type(`${n}-${L.RUN}`);
            await shot(tess, `465-number-${i}`);
            await tess.keyboard.press("Enter");
        }
        await tess.locator("h1").first().tap();
        await tess.locator(".o_form_button_save:visible").tap().catch(() => {});
        await until(async () => (await lines(id)).filter((li) => li.lot_name).length === 2);
        await shot(tess, "465-form");
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        const left = await admin.rpc("stock.quant", "search_read", [[["product_id", "=", products.boiler.id], ["location_id.usage", "=", "internal"], ["quantity", ">", 0]], ["lot_id"]]);
        ok(picked && left.length === 1 && left[0].lot_id[1] === `SN-1-${L.RUN}` && !tess.errors.length, JSON.stringify([await lines(id), left, tess.errors]));
    }],
    ["466", "The office: catalog with prices, another price and discount, and those are on the invoice", async (ok) => {
        const id = await s.order();
        await admin.open(`fsm.order/${id}`);
        await catalog(admin, true);
        await search(admin, products.pump.name);
        const mine = card(admin, products.pump.name);
        const price = /120/.test(await mine.innerText());
        await mine.locator("button", { hasText: "Add" }).click();
        await shot(admin, "466-catalog");
        await admin.locator(".o-kanban-button-back").click();
        await admin.waitForSelector(".o_form_view");
        await admin.locator(".o_notebook .nav-link", { hasText: "Materials" }).click();
        await admin.locator("div[name=pan_material_ids] td[name=price_unit]").first().click();
        await admin.locator("div[name=pan_material_ids] div[name=price_unit] input").fill("100");
        await admin.keyboard.press("Tab");
        await admin.locator("div[name=pan_material_ids] div[name=discount] input").fill("10");
        await admin.keyboard.press("Tab");
        await admin.locator(".o_form_button_save").click();
        await until(async () => (await lines(id))[0]?.discount === 10);
        await shot(admin, "466-form");
        await admin.rpc("fsm.order", "action_complete", [[id]]);
        const [line] = await lines(id);
        await admin.rpc("product.product", "write", [[products.pump.id], { taxes_id: [[6, 0, (await admin.rpc("account.tax", "search", [[["type_tax_use", "=", "sale"]]], { limit: 1 }))]] }]);
        await admin.rpc("fsm.order", "pan_action_create_invoice", [[id]]);
        const billed = await admin.rpc("account.move.line", "search_read", [[["pan_fsm_material_id", "=", line.id]], ["price_unit", "discount"]]);
        ok(price && line.price_unit === 100 && billed.length === 1 && billed[0].price_unit === 100 && billed[0].discount === 10 && !admin.errors.length, JSON.stringify([price, line, billed, admin.errors]));
    }],
    ["467", "Signed: no catalog, and an open one changes nothing", async (ok) => {
        const id = await s.order();
        await openPhone(id);
        await catalog(tess);
        await search(tess, products.pump.name);
        await admin.rpc("fsm.order", "write", [[id], { signature: L.PNG.toString("base64"), signed_by: "Ada" }]);
        await card(tess, products.pump.name).locator("button", { hasText: "Add" }).tap();
        await tess.waitForSelector(".modal", { timeout: 8000 });
        await shot(tess, "467-signed");
        const said = await tess.locator(".modal").innerText();
        await openPhone(id);
        const button = await tess.locator("button[name=pan_action_add_products]:visible").count();
        ok(/signed/.test(said) && !button && (await count(id)) === 0, said.replace(/\n/g, " "));
    }],
    ["474", "New Quotation on the work order, twice, and back to the order", async (ok) => {
        if (!(await admin.rpc("ir.model", "search_count", [[["model", "=", "sale.order"]]]))) return ok(true, "no Sales");
        const id = await s.order();
        const { name } = await s.read(id, ["name"]);
        await admin.open(`fsm.order/${id}`);
        await admin.locator("button[name=pan_action_new_quotation]:visible").dblclick();
        await admin.waitForSelector("div[name=partner_shipping_id], div[name=order_line]");
        await shot(admin, "474-quotation");
        const made = await admin.rpc("sale.order", "search_read", [[["origin", "=", name]], ["partner_id"]]);
        await admin.locator(".o_cp_action_menus button").first().click();
        await admin.locator(".o-dropdown-item", { hasText: "Work Order" }).last().click();
        await admin.waitForSelector("button[name=pan_action_view_quotations]");
        await shot(admin, "474-order");
        const count = await admin.locator("button[name=pan_action_view_quotations]").innerText();
        ok(made.length === 1 && made[0].partner_id[0] === s.customer && /1/.test(count) && !admin.errors.length, JSON.stringify([made, count, admin.errors]));
    }],
    ["475", "Sold, done, billed: the work on the sales order, the rest on the work order", async (ok) => {
        const fields = await admin.rpc("product.template", "fields_get", [["field_service_tracking"]]);
        if (!fields.field_service_tracking) return ok(true, "no fieldservice_sale");
        const tax = await admin.rpc("account.tax", "search", [[["type_tax_use", "=", "sale"]]], { limit: 1 });
        const [visit] = await admin.rpc("product.product", "create", [[{ name: `Yearly visit ${L.RUN}`, type: "service", list_price: 250, field_service_tracking: "line", taxes_id: [[6, 0, tax]] }]]);
        await admin.rpc("product.product", "write", [[products.pump.id], { taxes_id: [[6, 0, tax]] }]);
        const [sale] = await admin.rpc("sale.order", "create", [[{ partner_id: s.customer, order_line: [[0, 0, { product_id: visit }]] }]]);
        await admin.open(`sales/${sale}`);
        await admin.locator("button[name=action_confirm]:visible").first().click();
        await admin.locator("button[name=action_view_fsm_order]").click();
        await admin.waitForSelector("div[name=pan_title]");
        await shot(admin, "475-work-order");
        const [order] = await admin.rpc("fsm.order", "search_read", [[["sale_line_id.order_id", "=", sale]], ["pan_title", "location_id"]]);
        await admin.rpc("fsm.order", "write", [[order.id], { person_id: s.tess, pan_duration: 2 }]);
        await admin.rpc("pan.fsm.material", "create", [[{ order_id: order.id, product_id: products.pump.id }]]);
        await admin.rpc("fsm.order", "action_complete", [[order.id]]);
        await admin.open(`fsm.order/${order.id}`);
        await admin.locator("button[name=pan_action_create_invoice]:visible").click();
        await admin.waitForSelector("div[name=invoice_line_ids]");
        await shot(admin, "475-invoice");
        const rest = await admin.locator("div[name=invoice_line_ids]").innerText();
        ok(order.pan_title === `Yearly visit ${L.RUN}` && order.location_id[0] === s.location && rest.includes("Pump") && !rest.includes("Yearly") && !admin.errors.length, JSON.stringify([order, rest.replace(/\n/g, " "), admin.errors]));
    }],
    ["478", "A technician with Sales makes a quotation on the phone", async (ok) => {
        const [group] = await admin.rpc("ir.model.data", "search_read", [[["module", "=", "sales_team"], ["name", "=", "group_sale_salesman"]], ["res_id"]]);
        if (!group) return ok(true, "no Sales");
        const [user] = await admin.rpc("res.users", "search", [[["login", "=", "tess"]]]);
        await admin.rpc("res.users", "write", [[user], { group_ids: [[4, group.res_id]] }]);
        try {
            const id = await s.order();
            await openPhone(id);
            const button = tess.locator("button[name=pan_action_new_quotation]:visible");
            await button.scrollIntoViewIfNeeded();
            await shot(tess, "478-phone");
            await button.tap();
            await tess.waitForSelector("div[name=order_line]");
            await shot(tess, "478-quotation");
            await openPhone(id);
            const open = tess.locator("button[name=pan_action_view_quotations]:visible");
            await open.scrollIntoViewIfNeeded();
            await shot(tess, "478-after");
            ok(/1/.test(await open.innerText()) && !tess.errors.length, tess.errors.join());
        } finally {
            await admin.rpc("res.users", "write", [[user], { group_ids: [[3, group.res_id]] }]);
        }
    }],
]);
