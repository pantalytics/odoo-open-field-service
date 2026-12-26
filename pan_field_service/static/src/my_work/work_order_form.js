import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

/** The technician's screen of one work order, on a phone. */
export class WorkOrderController extends FormController {
    /** One tap next to Save took away everything they typed. */
    async discard() {
        if (!(await this.model.root.isDirty())) {
            return super.discard();
        }
        this.dialogService.add(ConfirmationDialog, {
            title: _t("Discard changes"),
            body: _t("What you filled in and did not save is lost."),
            confirmLabel: _t("Discard changes"),
            confirm: () => super.discard(),
            cancelLabel: _t("Keep"),
            cancel: () => {},
        });
    }

    /** Without a connection Odoo has no message to show: what they typed stays. */
    async onSaveError(error, options, leaving) {
        if (error instanceof ConnectionLostError) {
            throw error;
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
}

registry.category("views").add("pan_work_order", {
    ...formView,
    Controller: WorkOrderController,
});
