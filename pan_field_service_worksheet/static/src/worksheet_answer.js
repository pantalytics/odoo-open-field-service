import { isIOS } from "@web/core/browser/feature_detection";
import { localization } from "@web/core/l10n/localization";
import { deserializeDate, formatDate } from "@web/core/l10n/dates";
import { imageUrl } from "@web/core/utils/urls";
import { isBinarySize } from "@web/core/utils/binary";
import { FileUploader } from "@web/views/fields/file_handler";
import { fileTypeMagicWordMap, ImageField } from "@web/views/fields/image/image_field";
import { SignatureField } from "@web/views/fields/signature/signature_field";

import { Component, useEffect, useRef } from "@odoo/owl";

const PHOTO = 1920; // as large as the server keeps it

// A point or a comma: a keyboard of a phone has one of the two, not always the right one.
export function parseNumber(text) {
    const number = text.trim().replace(",", ".");
    return /^-?(\d+\.?\d*|\.\d+)$/.test(number) ? Number(number) : undefined;
}

export function formatNumber(number) {
    const text = number.toFixed(6).replace(/\.?0+$/, "");
    return text.replace(".", localization.decimalPoint);
}

// A photo of a phone is five times as large as what is kept of it.
async function smaller({ data, type }) {
    const image = new Image();
    image.src = `data:${type};base64,${data}`;
    try {
        await image.decode();
    } catch {
        return data; // no picture: the server says so
    }
    const ratio = PHOTO / Math.max(image.width, image.height);
    if (ratio >= 1) {
        return data;
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * ratio);
    canvas.height = Math.round(image.height * ratio);
    const context = canvas.getContext("2d");
    context.fillStyle = "white"; // under what is transparent
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85).split(",")[1];
}

/** One question, with the input of its type. */
export class WorksheetAnswer extends Component {
    static template = "pan_field_service_worksheet.Answer";
    static components = { FileUploader, SignatureField };
    static props = {
        record: Object,
        values: Object,
        readonly: Boolean,
        update: Function,
        setInvalid: Function,
        save: Function,
    };

    setup() {
        this.input = useRef("input");
        // What somebody is typing is not written over, by a save for one.
        useEffect(() => {
            const text = this.text;
            const el = this.input.el;
            if (el && el !== document.activeElement && !el.classList.contains("is-invalid")) {
                el.value = text;
            }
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

    /** The answer as it is read. */
    get readText() {
        const { value_check, value_date, choice_id } = this.props.values;
        const { unit } = this.props.record.data;
        switch (this.type) {
            case "check":
                return this.checks.find((c) => c.id === value_check)?.name;
            case "choice":
                return choice_id && choice_id.display_name;
            case "date":
                return value_date && formatDate(value_date);
            case "number":
                return this.text && [this.text, unit].filter(Boolean).join(" ");
        }
        return this.text;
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
        return `data:image/${fileTypeMagicWordMap[photo[0]] || "png"};base64,${photo}`;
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
            if (number !== undefined) {
                this.invalid(false);
                this.props.update({ value_number: number, number_filled: !!text.trim() });
            }
        } else if (this.type === "date") {
            this.props.update({ value_date: text ? deserializeDate(text) : false });
        } else {
            this.props.update({ value_text: text || false });
        }
    }

    onBlur(ev) {
        const { value } = ev.target;
        if (this.type === "number" && value.trim() && parseNumber(value) === undefined) {
            this.invalid(true);
        } else {
            ev.target.value = this.text;
        }
    }

    invalid(is) {
        this.input.el.classList.toggle("is-invalid", is);
        this.props.setInvalid(is);
    }

    onName(ev) {
        this.props.update({ signature_name: ev.target.value || false });
    }

    /** The signature field of Odoo, on what is filled in here. */
    get signing() {
        const { resModel, resId, fields } = this.props.record;
        return { resModel, resId, fields, data: this.props.values, update: this.props.update };
    }

    onCamera() {
        this.props.save(); // a phone short of memory closes the page now
    }

    async onPhoto(file) {
        this.props.update({ photo: await smaller(file) });
        this.props.save();
    }
}
