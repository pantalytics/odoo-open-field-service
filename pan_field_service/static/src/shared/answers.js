/** What the answers of a worksheet mean, for the form of a work order and for the page without
 *  a connection. As the server does it: pan_fsm_worksheet_condition.py. It imports nothing,
 *  and does nothing without pan_field_service_worksheet. */

const NAMES = { check: "value_check", date: "value_date", choice: "choice_id", photo: "photo" };

export function isAnswered(values) {
    const { question_type: type } = values;
    if (type === "heading") {
        return true;
    }
    if (type === "number") {
        return Boolean(values.number_filled);
    }
    if (type === "signature") {
        return Boolean(values.signature && values.signature_name);
    }
    if (type in NAMES) {
        return Boolean(values[NAMES[type]]);
    }
    return Boolean((values.value_text || "").trim());
}

/** A signature without a name is of nobody, also when it need not be there. */
export function isMissing(values) {
    return !isAnswered(values) && Boolean(values.required || values.signature);
}

/** Whether ``source`` has the answer that ``values`` waits for. */
function opens(source, values) {
    const wanted = values.condition_values || [];
    if (source.question_type === "check") {
        return wanted.includes(source.value_check);
    }
    if (source.question_type === "choice") {
        const id = source.choice_id?.id || source.choice_id;
        const chosen = (source.options || []).find((option) => option.id === id);
        return Boolean(chosen?.key) && wanted.includes(chosen.key);
    }
    return isAnswered(source);
}

/** Of one worksheet, in its order: the answers that are asked. One that depends on nothing
 *  before it is asked, also in what an older version left on a phone. */
export function shownAnswers(answers, valuesOf = (answer) => answer) {
    const earlier = new Map();
    return answers.filter((answer) => {
        const values = valuesOf(answer);
        const source = values.condition_key && earlier.get(values.condition_key);
        const isShown = !source || (source.isShown && opens(source.values, values));
        if (values.key) {
            earlier.set(values.key, { values, isShown });
        }
        return isShown;
    });
}
