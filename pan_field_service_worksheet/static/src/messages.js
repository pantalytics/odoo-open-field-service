import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";

/** ``pairs``: worksheet and text. The texts of one worksheet together. */
function byWorksheet(pairs) {
    const worksheets = {};
    for (const [worksheet, text] of pairs) {
        (worksheets[worksheet] ||= []).push(text);
    }
    return Object.entries(worksheets).map(([worksheet, texts]) => [worksheet, texts.join(", ")]);
}

export function missingText(answers) {
    const pairs = answers.map(({ data }) => [data.worksheet_id.display_name, data.name]);
    return byWorksheet(pairs)
        .map(([worksheet, names]) => `${worksheet}: ${names}`)
        .join(". ");
}

/** What somebody filled in on a worksheet that is gone. */
export function removedTexts(entries) {
    const pairs = entries.map(({ worksheet, question, values }) => {
        const text = values.value_text || values.signature_name;
        return [worksheet, text ? `${question}: ${text}` : question];
    });
    return byWorksheet(pairs).map(([worksheet, answers]) =>
        _t("%(worksheet)s was changed or removed. Not saved: %(answers)s", { worksheet, answers })
    );
}

/** What the customer did not have before them: the questions that somebody else answered,
 *  the worksheets that came and the ones that went. */
export function changedNames(seen, answers) {
    const before = new Map(seen.map((data) => [data.resId, data]));
    const now = new Set(answers.map(({ resId }) => resId));
    const names = answers
        .filter(({ resId, data }) => {
            const { version } = before.get(resId) || {};
            return version !== data.version && data.filled_by_id?.id !== user.userId;
        })
        .map(({ resId, data }) => (before.has(resId) ? data.name : data.worksheet_id.display_name));
    const gone = seen.filter(({ resId }) => !now.has(resId));
    return [...new Set([...names, ...gone.map((data) => data.worksheet_id.display_name)])];
}
