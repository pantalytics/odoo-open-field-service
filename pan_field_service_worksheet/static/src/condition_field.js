import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

import { Component } from "@odoo/owl";

/** Only when: an earlier question of the same template, and the answers at which this one is
 *  shown. The questions come from the form around it, so one that is not saved yet is in the
 *  list too. In a list it is text. */
export class WorksheetConditionField extends Component {
    static template = "pan_field_service_worksheet.Condition";
    static props = { ...standardFieldProps };

    get questions() {
        return this.props.record._parentRecord?.data.question_ids?.records || [];
    }

    /** All of them for a question that is not in the list yet. */
    get earlier() {
        const { key } = this.props.record.data;
        const at = this.questions.findIndex(({ data }) => data.key === key);
        const before = at < 0 ? this.questions : this.questions.slice(0, at);
        return before.filter(({ data }) => data.key && data.question_type !== "heading");
    }

    get key() {
        return this.props.record.data[this.props.name] || "";
    }

    get source() {
        return this.questions.find(({ data }) => data.key === this.key);
    }

    /** Moved, removed, or a heading since. */
    get isBroken() {
        return Boolean(this.key) && !this.earlier.includes(this.source);
    }

    get chosen() {
        return this.props.record.data.condition_values || [];
    }

    get values() {
        return this.valuesOf(this.source);
    }

    valuesOf(source) {
        const { question_type: type, options, option_ids } = source?.data || {};
        if (type === "check") {
            return [
                { key: "yes", name: _t("Yes") },
                { key: "no", name: _t("No") },
            ];
        }
        if (type !== "choice") {
            return [];
        }
        // Once it was opened here: ``options`` is what was saved.
        const typed = option_ids?.records;
        if (typed?.length === option_ids?.count && typed?.every(({ data }) => data.key)) {
            return typed.map(({ data }) => ({ key: data.key, name: data.name }));
        }
        return options || [];
    }

    get text() {
        if (!this.key) {
            return "";
        }
        const names = this.values.filter(({ key }) => this.chosen.includes(key));
        const answers = this.values.length
            ? names.map(({ name }) => name).join(", ")
            : _t("filled in");
        return `${this.source?.data.name || "?"}: ${answers || "?"}`;
    }

    onSource(ev) {
        const { record, name } = this.props;
        const source = this.earlier.find(({ data }) => data.key === ev.target.value);
        const changes = {
            [name]: source ? source.data.key : false,
            condition_values: source?.data.question_type === "check" ? ["yes"] : false,
        };
        // A new one comes after what it depends on.
        if (source && !this.questions.some(({ data }) => data.key === record.data.key)) {
            changes.sequence = Math.max(record.data.sequence, source.data.sequence);
        }
        record.update(changes);
    }

    onValue({ key }) {
        const { chosen } = this;
        const now = chosen.includes(key) ? chosen.filter((one) => one !== key) : [...chosen, key];
        const kept = this.values.map((value) => value.key).filter((one) => now.includes(one));
        this.props.record.update({ condition_values: kept.length ? kept : false });
    }
}

registry.category("fields").add("pan_worksheet_condition", {
    component: WorksheetConditionField,
    supportedTypes: ["char"],
});
