import { formatDate } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";

// A point or a comma: a keyboard of a phone has one of the two, not always the right one.
export function parseNumber(text) {
    const number = text.trim().replace(",", ".");
    return /^-?(\d+\.?\d*|\.\d+)$/.test(number) ? Number(number) : undefined;
}

export function formatNumber(number) {
    const text = number.toFixed(6).replace(/\.?0+$/, "");
    return text.replace(".", localization.decimalPoint);
}

/** To compare: what a save sends of it. */
export function plain(value) {
    if (value && typeof value === "object") {
        return value.toISODate ? value.toISODate() : value.id;
    }
    return value || false;
}

/** The answer as a person reads it. */
export function readText(record, values) {
    const text = values.value_text || values.signature_name;
    if (values.value_check) {
        const options = record.fields.value_check.selection;
        return options.find(([key]) => key === values.value_check)[1];
    }
    if (values.number_filled) {
        const { unit } = record.data;
        return [formatNumber(values.value_number), unit].filter(Boolean).join(" ");
    }
    if (values.value_date) {
        return formatDate(values.value_date);
    }
    return values.choice_id ? values.choice_id.display_name : text || "";
}
