let texts = {};

/** The words come with the work: Odoo's own translations are not here without a connection. */
export function setTexts(found) {
    texts = found || {};
}

export function translate(text) {
    return texts[text] || text;
}

export function _t(text, values) {
    const said = translate(text);
    if (values && typeof values === "object") {
        return said.replace(/%\((\w+)\)s/g, (_all, name) => values[name]);
    }
    return said.replace("%s", () => values);
}
