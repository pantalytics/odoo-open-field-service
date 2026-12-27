import { Component, useState } from "@odoo/owl";
import { bothNumbers, readNumber, showDate, showNumber } from "./format";
import { imageUrl, photoOf } from "./photo";
import { Pad, TextBox } from "./small";
import { _t } from "./text";

export function isAnswered(answer) {
    const { question_type: type } = answer;
    if (type === "number") {
        return answer.number_filled;
    }
    if (type === "signature") {
        return Boolean(answer.signature && answer.signature_name);
    }
    const names = { check: "value_check", date: "value_date", choice: "choice_id", photo: "photo" };
    return Boolean(String(answer[names[type] || "value_text"] || "").trim());
}

/** As the server sees it: a signature without a name is of nobody. */
export function isMissing(answer) {
    return (
        answer.question_type !== "heading" &&
        !isAnswered(answer) &&
        Boolean(answer.required || answer.signature)
    );
}

export function answerText(answer) {
    const { question_type: type } = answer;
    if (type === "check") {
        return { yes: _t("Yes"), no: _t("No") }[answer.value_check] || "";
    }
    if (type === "number") {
        const number = answer.number_filled ? showNumber(answer.value_number) : "";
        return [number, number && answer.unit].filter(Boolean).join(" ");
    }
    if (type === "choice") {
        return answer.options.find(({ id }) => id === answer.choice_id)?.name || "";
    }
    if (type === "photo") {
        return answer.photo ? _t("Photo") : "";
    }
    if (type === "signature") {
        return answer.signature_name || "";
    }
    if (type === "date") {
        return answer.value_date ? showDate(answer.value_date) : "";
    }
    return answer.value_text || "";
}

/** A question of a worksheet, as on the screen of the work order. */
export class Question extends Component {
    static template = "pan_field_service_offline.Question";
    static components = { Pad, TextBox };
    static props = {
        answer: Object,
        readonly: Boolean,
        isMarked: Boolean,
        update: Function, // values, and what goes with them
        wrong: Function, // whether what is typed is no answer
        say: Function,
    };

    setup() {
        this.imageUrl = imageUrl;
        this.answerText = answerText;
        this.state = useState({ raw: null, isSigning: false });
    }

    get type() {
        return this.props.answer.question_type;
    }

    get id() {
        return `answer-${this.props.answer.id}`;
    }

    get text() {
        const { answer } = this.props;
        if (this.state.raw !== null) {
            return this.state.raw;
        }
        if (this.type === "number") {
            return answer.number_filled ? showNumber(answer.value_number) : "";
        }
        return (this.type === "date" ? answer.value_date : answer.value_text) || "";
    }

    get whichNumber() {
        const both = this.state.raw !== null && bothNumbers(this.state.raw);
        return both ? _t("Is this %(one)s or %(other)s?", both) : "";
    }

    get isOutOfRange() {
        const { value_number, number_filled, has_lowest, lowest, has_highest, highest } =
            this.props.answer;
        return (
            this.type === "number" &&
            number_filled &&
            ((has_lowest && value_number < lowest) || (has_highest && value_number > highest))
        );
    }

    /** The keyboard of an iPhone with numbers has no minus. */
    get inputMode() {
        const { has_lowest, lowest } = this.props.answer;
        const isApple = /iPad|iPhone|iPod/.test(navigator.userAgent);
        return isApple && !(has_lowest && lowest >= 0) ? "text" : "decimal";
    }

    onCheck(value) {
        const { value_check } = this.props.answer;
        this.props.update({ value_check: value_check === value ? false : value });
    }

    onChoice(id) {
        this.props.update({ choice_id: !id || this.props.answer.choice_id === id ? false : id });
    }

    onText(text) {
        if (this.type === "date") {
            this.props.update({ value_date: text || false });
        } else if (this.type === "number") {
            const number = text.trim() ? readNumber(text) : false;
            this.state.raw = number === undefined ? text : null;
            this.props.wrong(number === undefined);
            if (number !== undefined) {
                const values = { value_number: number, number_filled: number !== false };
                this.props.update(values, { quiet: 1500 });
            }
        } else {
            this.props.update({ value_text: text || false }, { quiet: 1500 });
        }
    }

    async onPhoto(ev) {
        const [file] = ev.target.files;
        ev.target.value = "";
        if (!file) {
            return;
        }
        try {
            const { large, small } = await photoOf(file);
            this.props.update({}, { file: { name: "photo", value: large }, shown: { photo: small } });
        } catch {
            this.props.say(_t("This photo cannot be used."));
        }
    }

    onRemovePhoto() {
        this.props.update({ photo: false }, { file: null, shown: { photo: "" } });
    }

    onSigned({ name, picture }) {
        this.state.isSigning = false;
        const file = { name: "signature", value: picture };
        const shown = { signature: true, signature_small: picture };
        this.props.update({ signature_name: name }, { file, shown });
    }

    onRemoveSignature() {
        const shown = { signature: false, signature_small: "" };
        this.props.update({ signature: false, signature_name: false }, { file: null, shown });
    }
}
