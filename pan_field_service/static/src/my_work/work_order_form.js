import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError, rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useBus } from "@web/core/utils/hooks";
import { RelationalModel } from "@web/model/relational_model/relational_model";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";
import { loadPad } from "./signature";

/** A button saves too, and Odoo does not ask the form what to do when that is refused. */
class WorkOrderRecord extends RelationalModel.Record {
    _save(options = {}) {
        const { onRefused } = this.model;
        const onError = this.config.isRoot && onRefused ? { onError: onRefused } : {};
        return super._save({ ...onError, ...options });
    }
}

class WorkOrderModel extends RelationalModel {
    // Odoo shows what the browser kept from last time first. What somebody types or taps in
    // that moment is lost when the real order comes in.
    static withCache = false;
    static Record = WorkOrderRecord;
}

// Stop comes where Start was: the second tap of a double tap is not for it.
const TWICE = 700;
const CLOCK = ["pan_action_start", "pan_action_stop"];

/** The technician's screen of one work order, on a phone. */
export class WorkOrderController extends FormController {
    setup() {
        super.setup();
        this.isOffline = false;
        this.model.onRefused = (error, options) => this.onSaveError(error, options);
        loadPad().catch(() => {}); // it is asked again at the signature
        useBus(rpcBus, "RPC:RESPONSE", ({ detail }) => this.onResponse(detail));
    }

    /** Odoo says that once, and then nothing until its own next look at the connection. */
    onResponse({ data, settings, error }) {
        this.isOffline = error instanceof ConnectionLostError;
        const { model, method } = data.params || {}; // none when Odoo looks whether it is back
        const isButton = model === this.props.resModel && method?.startsWith("pan_action_");
        if (error instanceof RPCError && isButton && !this.model.root.dirty) {
            this.model.root.load(); // somebody was first: show what it is now
        }
        if (this.isOffline && model === this.props.resModel && !settings.silent) {
            const message = this.model.root.dirty
                ? _t("No connection. Not saved yet.")
                : _t("No connection. Try again later.");
            this.env.services.notification.add(message, { type: "warning" });
        }
    }

    /** The browser says that it sent everything, also without a connection. A signature is
     *  not made again when the customer has left. */
    async beforeUnload(ev) {
        if (this.model.root.dirty && (this.isOffline || !navigator.onLine)) {
            ev.preventDefault();
            ev.returnValue = "Unsaved changes";
            return;
        }
        return super.beforeUnload(ev);
    }

    /** One tap next to Save took away everything they typed. */
    async discard() {
        if (!(await this.model.root.isDirty())) {
            return super.discard();
        }
        this.dialogService.add(ConfirmationDialog, {
            title: _t("Discard changes"),
            body: _t("What you filled in and did not save is lost."),
            confirmLabel: _t("Discard changes"),
            confirm: async () => {
                await super.discard();
                await this.readAgain();
            },
            cancelLabel: _t("Keep"),
            cancel: () => {},
        });
    }

    /** Somebody else can have changed it, or let the customer sign. */
    async readAgain() {
        if (this.model.root.resId && !this.isOffline) {
            await this.model.root.load();
        }
    }

    /** Signed by somebody else since it was opened. Not when a widget shows that itself. */
    async isSignedMeanwhile() {
        const { resId, resModel, data } = this.model.root;
        if (!resId || data.pan_signed) {
            return false;
        }
        const [now] = await this.orm.silent.read(resModel, [resId], ["pan_signed"]);
        const detail = { changes: Object.keys(this.model.root._getChanges()), isShown: false };
        this.model.bus.trigger("PAN_SIGNED_MEANWHILE", detail);
        return now?.pan_signed && !detail.isShown;
    }

    /** What they typed cannot be saved any more. Keep, to copy it first. */
    askDiscard(discard, leaving) {
        const asked = new Promise((resolve) => {
            this.dialogService.add(ConfirmationDialog, {
                title: _t("Signed by the customer"),
                body: _t("The customer signed meanwhile. What you filled in cannot be saved."),
                confirmLabel: _t("Discard changes"),
                confirm: async () => {
                    if (leaving) {
                        discard();
                    } else {
                        await super.discard();
                        await this.readAgain();
                    }
                    resolve(true);
                },
                cancelLabel: _t("Keep"),
                cancel: () => resolve(false),
            });
        });
        return leaving ? asked : false; // the save that waits for this would hold up the rest
    }

    /** Without a connection Odoo has no message to show: what they typed stays. */
    async onSaveError(error, options, leaving) {
        if (error instanceof ConnectionLostError) {
            throw error;
        }
        if (await this.isSignedMeanwhile().catch(() => false)) {
            return this.askDiscard(options.discard, leaving);
        }
        return super.onSaveError(error, options, leaving);
    }

    /** What is on the screen may have a reason not to go on after the save. */
    async beforeExecuteActionButton(clickParams) {
        const saved = await super.beforeExecuteActionButton(clickParams);
        if (saved === false) {
            return false;
        }
        const proms = [];
        this.model.bus.trigger("PAN_BEFORE_BUTTON", { name: clickParams.name, proms });
        return (await Promise.all(proms)).includes(false) ? false : saved;
    }

    async afterExecuteActionButton(clickParams) {
        await super.afterExecuteActionButton(clickParams);
        const { el } = this.rootRef;
        if (CLOCK.includes(clickParams.name) && el) {
            el.classList.add("o_pan_just_pressed");
            setTimeout(() => el.classList.remove("o_pan_just_pressed"), TWICE);
        }
    }
}

registry.category("views").add("pan_work_order", {
    ...formView,
    Controller: WorkOrderController,
    Model: WorkOrderModel,
});
