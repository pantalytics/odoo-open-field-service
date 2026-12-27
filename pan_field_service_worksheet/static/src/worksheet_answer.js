import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { isIOS } from "@web/core/browser/feature_detection";
import { deserializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { imageUrl } from "@web/core/utils/urls";
import { isBinarySize } from "@web/core/utils/binary";
import { FileUploader } from "@web/views/fields/file_handler";
import { fileTypeMagicWordMap, ImageField } from "@web/views/fields/image/image_field";
import { photoOf } from "@pan_field_service/my_work/photo";
import { WorkOrderSignature } from "@pan_field_service/my_work/signature";
import { bothNumbers, formatNumber, parseNumber, readText } from "./reading";

import { Component, status, useEffect, useRef, useState } from "@odoo/owl";

/** One question, with the input of its type. */
export class WorksheetAnswer extends Component {
    static template = "pan_field_service_worksheet.Answer";
    static components = { FileUploader, WorkOrderSignature };
    static props = {
        record: Object,
        values: Object,
        readonly: Boolean,
        update: Function,
        save: Function,
        raw: { type: String, optional: true },
        isMarked: { type: Boolean, optional: true },
        // What this person had filled in, when somebody else was first.
        theirs: { type: Object, optional: true },
        useMine: Function,
        useTheirs: Function,
    };

    setup() {
        this.input = useRef("input");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.state = useState({ isRefused: false });
        // What somebody is typing is not written over by a save, except by what somebody
        // else filled in: they read that first.
        useEffect(() => {
            const { raw, theirs } = this.props;
            const text = raw === undefined ? this.text : raw;
            const el = this.input.el;
            if (el && (el !== document.activeElement || (theirs && theirs !== this.shown))) {
                el.value = text;
            }
            this.shown = theirs;
        });
    }

    get type() {
        return this.props.record.data.question_type;
    }

    get id() {
        return `pan_answer_${this.props.record.resId}`;
    }

    /** The answer as it is in an input. */
    get text() {
        const { value_text, value_number, number_filled, value_date } = this.props.values;
        if (this.type === "number") {
            return number_filled ? formatNumber(value_number) : "";
        }
        if (this.type === "date") {
            return value_date ? value_date.toISODate() : "";
        }
        return value_text || "";
    }

    get readText() {
        return readText(this.props.record, this.props.values);
    }

    get mineText() {
        const { values, raw } = this.props.theirs;
        return raw || readText(this.props.record, values);
    }

    get mineImage() {
        const { photo, signature } = this.props.theirs.values;
        return this.imageData(photo || signature);
    }

    get changedBy() {
        return _t("%s changed this.", this.props.record.data.filled_by_name || "?");
    }

    /** "-" and "," are the beginning of a number. */
    get isWrong() {
        const { raw } = this.props;
        return raw !== undefined && !/^-?[.,]?$/.test(raw.trim());
    }

    get whichNumber() {
        const both = this.props.raw && bothNumbers(this.props.raw);
        return both && _t("Is this %(one)s or %(other)s?", both);
    }

    get checks() {
        const options = this.props.record.fields.value_check.selection;
        return options.map(([id, name]) => ({ id, name }));
    }

    get outOfRange() {
        const { value_number, number_filled } = this.props.values;
        const { has_lowest, lowest, has_highest, highest } = this.props.record.data;
        return (
            this.type === "number" &&
            number_filled &&
            ((has_lowest && value_number < lowest) || (has_highest && value_number > highest))
        );
    }

    /** The keyboard of an iPhone with numbers has no minus. */
    get inputMode() {
        const { has_lowest, lowest } = this.props.record.data;
        return isIOS() && !(has_lowest && lowest >= 0) ? "text" : "decimal";
    }

    get acceptedFiles() {
        const field = Object.create(ImageField.prototype);
        field.props = { acceptedFileExtensions: "image/*" };
        return field.acceptedFileExtensions;
    }

    get photo() {
        const { photo } = this.props.values;
        const { resModel, resId, data } = this.props.record;
        if (!photo) {
            return false;
        }
        if (isBinarySize(photo)) {
            return imageUrl(resModel, resId, "photo_1024", { unique: data.write_date });
        }
        return this.imageData(photo);
    }

    imageData(data) {
        return data && `data:image/${fileTypeMagicWordMap[data[0]] || "png"};base64,${data}`;
    }

    onCheck(id) {
        this.props.update({ value_check: this.props.values.value_check === id ? false : id });
    }

    onChoice(choice) {
        const chosen = this.props.values.choice_id;
        const again = !choice || (chosen && chosen.id === choice.id);
        this.props.update({
            choice_id: again ? false : { id: choice.id, display_name: choice.name },
        });
    }

    onSelect(ev) {
        this.onChoice(this.props.record.data.options.find((o) => o.id === +ev.target.value));
    }

    /** With every key: a phone can close the page at any moment. */
    onInput(ev) {
        const text = ev.target.value;
        if (this.type === "number") {
            const number = text.trim() ? parseNumber(text) : 0;
            if (number === undefined) {
                this.props.update({}, text);
            } else {
                this.props.update({ value_number: number, number_filled: !!text.trim() });
            }
        } else if (this.type === "date") {
            this.props.update({ value_date: text ? deserializeDate(text) : false });
        } else {
            this.props.update({ value_text: text || false });
        }
    }

    onBlur(ev) {
        if (this.props.raw === undefined) {
            ev.target.value = this.text;
        }
    }

    onName(ev) {
        this.props.update({ signature_name: ev.target.value || false });
    }

    /** The signature field of Odoo, on what is filled in here. */
    get signing() {
        const { resModel, resId, fields } = this.props.record;
        const update = (changes) => this.props.update(changes);
        return { resModel, resId, fields, data: this.props.values, update };
    }

    onCamera() {
        this.props.save(); // a phone short of memory closes the page now
    }

    /** The phone has it no more when it was taken here. */
    onRemovePhoto() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Remove photo"),
            body: this.props.record.data.name,
            confirmLabel: _t("Remove"),
            confirm: () => {
                this.props.update({ photo: false });
            },
            cancel: () => {},
        });
    }

    async onPhoto(file) {
        let photo;
        const { name } = this.props.record.data;
        try {
            photo = await photoOf(file);
        } catch {
            const message = _t("%s: this is no photo that can be used.", name);
            this.notification.add(message, { type: "danger" });
            this.state.isRefused = true;
            setTimeout(() => (this.state.isRefused = false), 10000); // the photo before it is good
            return;
        }
        if (status(this) === "destroyed") {
            // They went to another order while the phone was still reading it.
            const message = _t("Not saved, make it again: %s", name);
            this.notification.add(message, { type: "warning", sticky: true });
            return;
        }
        this.state.isRefused = false;
        this.props.update({ photo });
        this.props.save();
    }
}
