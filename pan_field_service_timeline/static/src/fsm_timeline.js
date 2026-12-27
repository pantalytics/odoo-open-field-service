// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { PanGanttController } from "@pan_web_gantt/pan_gantt_controller";
import { PanGanttModel } from "@pan_web_gantt/pan_gantt_model";
import { PanGanttRenderer } from "@pan_web_gantt/pan_gantt_renderer";
import { panGanttView } from "@pan_web_gantt/pan_gantt_view";

const WORKERS = "pan_worker_ids";

export class FsmTimelineModel extends PanGanttModel {
    static services = ["notification"];

    setup(params, services) {
        super.setup(params, services);
        this.notification = services.notification;
        // A week does not fit on a phone.
        const chosen = params.state?.scale || browser.localStorage.getItem(this.storageKey);
        if (this.env.isSmall && !chosen) {
            this.scale = "day";
        }
    }

    emptyLabel(name) {
        return [WORKERS, "person_id"].includes(name) ? _t("Unassigned") : super.emptyLabel(name);
    }

    /** The form has the worker who leads, and not everybody as one field. */
    newContext(row, start, stop) {
        const { [`default_${WORKERS}`]: workers, ...context } = super.newContext(row, start, stop);
        if (workers?.length) {
            context.default_person_id = workers[0][1];
        }
        if (start !== undefined) {
            // The form works out the end from the start and this.
            context.default_scheduled_duration = (stop - start) / 3600000;
        }
        return context;
    }

    async save(record, ...args) {
        await super.save(record, ...args);
        await this.warn(record.id);
    }

    async plan(id, ...args) {
        await super.plan(id, ...args);
        await this.warn(id);
    }

    /** What the form says of a plan: double booked, a day off. */
    async warn(id) {
        const [order] = await this.orm.read(this.meta.resModel, [id], ["pan_plan_warning"]);
        if (order?.pan_plan_warning) {
            this.notification.add(order.pan_plan_warning.replaceAll("\n", " "), { type: "warning" });
        }
    }
}

export class FsmTimelineRenderer extends PanGanttRenderer {
    look(bar) {
        if (!bar.look && super.look(bar)) {
            const { pan_timer_running, pan_is_cancelled } = bar.record.raw;
            if (pan_timer_running) {
                bar.look.classes += " o_pan_fsm_running";
                bar.look.aria = `${_t("Running")}, ${bar.look.aria}`;
            } else if (pan_is_cancelled) {
                bar.look.classes += " o_pan_fsm_cancelled";
                bar.look.aria = `${_t("Cancelled")}, ${bar.look.aria}`;
            }
        }
        return bar.look;
    }
}

export class FsmTimelineController extends PanGanttController {
    /** What is started or signed stays where it is, but its form is still the planner's to edit. */
    open(record) {
        const { canEdit } = this.model.meta;
        this.addDialog(FormViewDialog, {
            resModel: this.props.resModel,
            resId: record.id,
            viewId: this.formViewId,
            title: this.model.getLabel(record, { path: [] }),
            context: this.model.newContext(),
            preventEdit: !canEdit,
            readonly: !canEdit,
            onRecordSaved: () => this.model.load(),
        });
    }
}

registry.category("views").add("pan_fsm_timeline", {
    ...panGanttView,
    Controller: FsmTimelineController,
    Model: FsmTimelineModel,
    Renderer: FsmTimelineRenderer,
});
