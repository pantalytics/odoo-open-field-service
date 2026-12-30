import { shownAnswers } from "@pan_field_service/shared/answers";

/** The records of ``answers`` that are asked. One order can have a worksheet twice, so each
 *  on its own. ``valuesOf``: with what is not saved yet. */
export function shownIn(answers, valuesOf) {
    const worksheets = new Map();
    for (const answer of answers) {
        const { id } = answer.data.worksheet_id;
        worksheets.set(id, [...(worksheets.get(id) || []), answer]);
    }
    return [...worksheets.values()].flatMap((sheet) => shownAnswers(sheet, valuesOf));
}
