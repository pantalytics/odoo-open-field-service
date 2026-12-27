import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { RPCError, rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { WorksheetAnswer } from "./worksheet_answer";
import { isAnswered, isMissing } from "@pan_field_service/shared/answers";
import { shownIn } from "./conditions";
import { keeperOf } from "./worksheet_keeper";

import {
    Component,
    onMounted,
    onWillUnmount,
    status,
    useEffect,
    useExternalListener,
    useState,
} from "@odoo/owl";

// The server asks for the answers at these.
const FINAL = ["pan_action_sign", "pan_action_finish", "pan_action_finish_unsigned"];

/** Every answer of a work order under each other, to fill in without a dialog. */
export class WorksheetAnswersField extends Component {
    static template = "pan_field_service_worksheet.Answers";
    static components = { WorksheetAnswer };
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        const { model } = this.props.record;
        const notification = useService("notification");
        const keeper = keeperOf(model, { orm: this.orm, notification });
        this.keeper = keeper;
        this.waiting = useState(keeper.waiting);
        this.state = useState(keeper.state);

        useBus(model.bus, "NEED_LOCAL_CHANGES", ({ detail }) => detail.proms.push(keeper.settle()));
        useBus(model.bus, "WILL_SAVE_URGENTLY", () => keeper.applyNow());
        useBus(model.bus, "PAN_BEFORE_BUTTON", ({ detail }) => {
            if (FINAL.includes(detail.name)) {
                detail.proms.push(this.beforeFinal());
            }
        });
        useBus(model.bus, "PAN_SIGNED_MEANWHILE", ({ detail }) => {
            detail.isShown ||= this.isOurs(detail.changes);
        });
        useBus(rpcBus, "RPC:RESPONSE", ({ detail }) => {
            keeper.onResponse(detail.error);
            const { model: name, method } = detail.data.params || {};
            if (detail.error instanceof RPCError && method === "web_save" && name === "fsm.order") {
                this.readSigned();
            }
        });
        useExternalListener(window, "online", () => keeper.lost && keeper.retry(0));
        useSetupAction({
            beforeLeave: () => this.beforeLeave(),
            beforeUnload: (ev) => {
                const { wouldBeLost } = keeper;
                keeper.isClosing = true;
                if (wouldBeLost) {
                    ev.preventDefault();
                    ev.returnValue = "Unsaved changes";
                }
                // Only when it stays.
                setTimeout(() => {
                    keeper.isClosing = false;
                    wouldBeLost && keeper.again();
                }, 500);
            },
        });
        // Another order with the pager, and Discard.
        useEffect(
            () => {
                keeper.open(this.props.readonly);
            },
            () => [this.props.record.resId, this.props.record.dirty]
        );
        onMounted(() => keeper.lost && keeper.retry());
        onWillUnmount(() => keeper.stop());
    }

    /** What became of the last save can have changed since: only what is true now stops. */
    async beforeFinal() {
        await this.keeper.checking;
        if (this.props.readonly) {
            return true;
        }
        await this.keeper.readNew();
        return this.keeper.mayGoOn();
    }

    /** The form saves; this waits for what became of the answers. */
    async beforeLeave() {
        const { keeper } = this;
        if (!Object.keys(keeper.entries).length && !this.props.record.dirty) {
            return true;
        }
        keeper.isLeaving = true;
        keeper.checking = Promise.resolve(true); // of this save, not of the one before
        try {
            await this.props.record.isDirty();
            await new Promise((resolve) => setTimeout(resolve));
            await this.props.record.model.mutex.getUnlockedDef();
            return await keeper.checking;
        } finally {
            keeper.isLeaving = false;
        }
    }

    isOurs(changes) {
        return changes.every((name) => [this.props.name, "pan_worksheet_seen"].includes(name));
    }

    /** Refused, because somebody let the customer sign meanwhile: show that. What was filled
     *  in is named. Anything else they typed stays on the screen, to copy. */
    async readSigned() {
        const { record } = this.props;
        const { resId, resModel } = record;
        if (record.data.pan_signed || !resId) {
            return;
        }
        const [now] = await this.orm.silent.read(resModel, [resId], ["pan_signed"]);
        const changes = Object.keys(await record.getChanges());
        const isHere = status(this) !== "destroyed" && record.resId === resId;
        if (now?.pan_signed && this.isOurs(changes) && isHere) {
            this.keeper.orderId = false;
            await this.keeper.open(false);
        }
    }

    get worksheets() {
        const worksheets = new Map();
        const { records } = this.props.record.data[this.props.name];
        for (const answer of shownIn(records, (each) => this.values(each))) {
            const { id, display_name: name } = answer.data.worksheet_id;
            if (!worksheets.has(id)) {
                const mayRemove = !this.props.readonly && answer.data.may_remove;
                worksheets.set(id, { id, name, mayRemove, answers: [], done: 0, asked: 0 });
            }
            const worksheet = worksheets.get(id);
            worksheet.answers.push(answer);
            if (answer.data.question_type !== "heading") {
                worksheet.asked++;
                worksheet.done += isAnswered(this.values(answer)) ? 1 : 0;
            }
        }
        return [...worksheets.values()];
    }

    values(answer) {
        return { ...answer.data, ...this.waiting[answer.resId] };
    }

    isMarked(answer) {
        const { marked } = this.state;
        return marked && !this.props.readonly && isMissing(this.values(answer));
    }

    /** Not waited for: the camera opens on the tap or not at all. */
    save() {
        this.props.record.save();
    }

    remove(worksheet) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Remove %s", worksheet.name),
            body: worksheet.done
                ? _t("Everything filled in on it is removed too.")
                : _t("Nothing is filled in on it."),
            confirmLabel: _t("Remove"),
            confirm: async () => {
                const { record } = this.props;
                if (await record.save()) {
                    await this.keeper.checking;
                    await this.orm.call("pan.fsm.worksheet", "pan_action_remove", [
                        [worksheet.id],
                    ]);
                    await record.load();
                }
            },
            cancel: () => {},
        });
    }
}

registry.category("fields").add("pan_worksheet_answers", {
    component: WorksheetAnswersField,
    supportedTypes: ["one2many"],
    useSubView: true,
});
