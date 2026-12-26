import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { WorksheetAnswer } from "./worksheet_answer";

import { Component, toRaw, useState } from "@odoo/owl";

/** Every answer of a work order under each other, to fill in without a dialog. */
export class WorksheetAnswersField extends Component {
    static template = "pan_field_service_worksheet.Answers";
    static components = { WorksheetAnswer };
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        // Filled in while a save was on its way: what comes back from the server takes
        // the place of the records, so these wait for it.
        this.waiting = useState({});
        this.invalid = new Set();
        const { bus } = this.props.record.model;
        useBus(bus, "NEED_LOCAL_CHANGES", ({ detail }) => detail.proms.push(this.settle()));
        useBus(bus, "WILL_SAVE_URGENTLY", () => this.apply());
    }

    get answers() {
        return this.props.record.data[this.props.name].records;
    }

    get worksheets() {
        const worksheets = new Map();
        for (const answer of this.answers) {
            const { id, display_name: name } = answer.data.worksheet_id;
            if (!worksheets.has(id)) {
                const mayRemove = !this.props.readonly && answer.data.may_remove;
                worksheets.set(id, { id, name, mayRemove, answers: [], done: 0, asked: 0 });
            }
            const worksheet = worksheets.get(id);
            worksheet.answers.push(answer);
            if (answer.data.question_type !== "heading") {
                worksheet.asked++;
                worksheet.done += this.isAnswered(answer) ? 1 : 0;
            }
        }
        return [...worksheets.values()];
    }

    values(answer) {
        return { ...answer.data, ...this.waiting[answer.resId] };
    }

    isAnswered(answer) {
        const values = this.values(answer);
        return {
            check: () => values.value_check,
            text: () => (values.value_text || "").trim(),
            long_text: () => (values.value_text || "").trim(),
            number: () => values.number_filled,
            date: () => values.value_date,
            choice: () => values.choice_id,
            photo: () => values.photo,
            signature: () => values.signature && values.signature_name,
        }[values.question_type]();
    }

    async update(id, changes) {
        this.waiting[id] = { ...this.waiting[id], ...changes };
        await this.settle();
    }

    async settle() {
        await this.props.record.model.mutex.getUnlockedDef();
        await this.apply();
    }

    find(id) {
        return this.answers.find((answer) => answer.resId === Number(id));
    }

    async apply() {
        const updates = Object.entries(this.waiting).map(async ([id, changes]) => {
            const answer = this.find(id);
            await answer?.update({ ...changes });
            if (this.waiting[id] === changes && toRaw(this.find(id)) === toRaw(answer)) {
                delete this.waiting[id];
            }
        });
        await Promise.all(updates);
    }

    setInvalid(id, is) {
        const { record, name } = this.props;
        const had = this.invalid.size;
        this.invalid[is ? "add" : "delete"](id);
        if (is) {
            record.setInvalidField(name);
        } else if (had && !this.invalid.size) {
            record.resetFieldValidity(name);
        }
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
