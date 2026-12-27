// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { beforeEach, expect, test } from "@odoo/hoot";
import { hover, pointerDown, pointerUp, queryAllTexts, queryRect } from "@odoo/hoot-dom";
import { animationFrame, mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    defineParams,
    fields,
    getMockEnv,
    mockService,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class Person extends models.Model {
    _name = "fsm.person";
    name = fields.Char();
    _records = [
        { id: 1, name: "Ann" },
        { id: 2, name: "Bob" },
    ];
}

class Order extends models.Model {
    _name = "fsm.order";
    name = fields.Char();
    person_id = fields.Many2one({ relation: "fsm.person" });
    pan_worker_ids = fields.Many2many({ relation: "fsm.person" });
    scheduled_date_start = fields.Datetime();
    scheduled_date_end = fields.Datetime();
    scheduled_duration = fields.Float();
    pan_timer_running = fields.Boolean();
    pan_timeline_fixed = fields.Boolean();
    pan_plan_warning = fields.Text();
    _records = [
        { id: 1, name: "Boiler", pan_worker_ids: [1], scheduled_date_start: "2026-12-22 08:00:00", scheduled_date_end: "2026-12-22 10:00:00", pan_plan_warning: "Bob is off on 12/23/2026.\nBob is also planned." },
        { id: 2, name: "Pump", pan_worker_ids: [1, 2], pan_timer_running: true, pan_timeline_fixed: true, scheduled_date_start: "2026-12-24 08:00:00", scheduled_date_end: "2026-12-24 10:00:00" },
    ];
    _views = {
        form: `<form><field name="name"/><field name="person_id"/><field name="scheduled_date_start"/><field name="scheduled_duration"/></form>`,
    };
}

defineMailModels();
defineModels([Person, Order]);
defineParams({ lang_parameters: { week_start: 1, time_format: "%H:%M:%S" } });

const arch = `
    <pan_gantt js_class="pan_fsm_timeline" date_start="scheduled_date_start" date_stop="scheduled_date_end"
        default_group_by="pan_worker_ids" swap="pan_worker_ids" scales="day,week,month" default_scale="week"
        label_fields="name" readonly="pan_timeline_fixed" delete="0">
        <field name="name"/><field name="pan_timer_running" invisible="1"/><field name="pan_timeline_fixed" invisible="1"/>
        <field name="pan_worker_ids" invisible="1"/>
    </pan_gantt>`;
const mount = (options = {}) => mountView({ type: "pan_gantt", resModel: "fsm.order", arch, ...options });
const cells = (row) => `.o_pan_gantt_row:eq(${row}) .o_pan_gantt_cells`;
const at = (row, column) => {
    const { width, height } = queryRect(cells(row));
    return { relative: true, position: { x: (width * column) / 7, y: height - 3 } };
};
const toWeek = async () => {
    if (getMockEnv().isSmall) {
        await contains(".scale_button_selection").click();
        await contains(".o_scale_button_week").click();
    }
};

beforeEach(() => {
    mockDate("2026-12-22 07:00:00");
    mockTimeZone(0);
    onRpc("pan_gantt_load", function ({ args }) {
        const [domain, names, start, stop, , period] = args;
        expect.step(period.first_day === period.last_day ? "day" : "week");
        const records = this.env["fsm.order"].search_read(
            [...domain, [start, "<", period.stop], [stop, ">", period.start]], names
        );
        const rows = [{ id: false, name: "Unassigned" }, { id: 1, name: "Ann" }, { id: 2, name: "Bob" }];
        return { records, count: records.length, rows, info: {}, marks: [], names: {} };
    });
});

test("opens on the week, and on a phone on the day", async () => {
    await mount();
    expect.verifySteps([getMockEnv().isSmall ? "day" : "week"]);
    expect(queryAllTexts(".o_pan_gantt_name")).toEqual(["Unassigned", "Ann", "Bob"]);
});

test("an order with two workers is on both rows, and running shows", async () => {
    await mount();
    await toWeek();
    expect(`.o_pan_gantt_bar[data-id="2"]`).toHaveCount(2);
    expect(".o_pan_fsm_running").toHaveCount(2);
    expect(`.o_pan_gantt_bar[data-id="2"] .o_pan_gantt_handle`).toHaveCount(0);
    expect.verifySteps(getMockEnv().isSmall ? ["day", "week"] : ["week"]);
});

test("a new order in a row has its worker and its length", async () => {
    await mount();
    await toWeek();
    await contains(cells(2)).click();
    await animationFrame();
    expect(".modal .o_field_widget[name=person_id] input").toHaveValue("Bob");
    expect(".modal .o_field_widget[name=scheduled_duration] input").toHaveValue("8.00");
    await contains(".modal .o_form_button_cancel").click();
    expect.verifySteps(getMockEnv().isSmall ? ["day", "week", "week"] : ["week", "week"]);
});

test.tags("desktop");
test("a drag to another worker swaps the two, and says what is wrong with the plan", async () => {
    mockService("notification", { add: (message, { type }) => expect.step(`${type}: ${message}`) });
    onRpc("fsm.order", "pan_gantt_write", ({ args }) => {
        const [ids, vals, seen] = args;
        expect(ids).toEqual([1]);
        expect(vals).toEqual({
            scheduled_date_start: "2026-12-23 08:00:00",
            scheduled_date_end: "2026-12-23 10:00:00",
            pan_worker_ids: [[3, 1], [4, 2]],
        });
        expect(seen.pan_worker_ids).toEqual([1]);
        expect.step("write");
        return true;
    });
    await mount();
    await pointerDown(`.o_pan_gantt_bar[data-id="1"] .o_pan_gantt_text`);
    await hover(cells(2), at(2, 2.2));
    await hover(cells(2), at(2, 2.2));
    await animationFrame();
    await pointerUp(cells(2), at(2, 2.2));
    await animationFrame();
    await animationFrame();
    expect.verifySteps(["week", "write", "week", "warning: Bob is off on 12/23/2026. Bob is also planned."]);
});
