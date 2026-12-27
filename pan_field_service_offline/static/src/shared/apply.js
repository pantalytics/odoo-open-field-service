/** What an order looks like with something done to it that the server may not know yet.
 *  Used for what is on the screen, and for the copy on the phone after it was sent. */

const HOUR = 3600 * 1000;

function hoursBetween(from, to) {
    return Math.max(0, (to - Date.parse(from)) / HOUR);
}

function stopClock(order, at) {
    if (order.clock) {
        order.hours += hoursBetween(order.clock, at);
        order.stopped = new Date(at).toISOString();
        order.clock = null;
    }
}

const DO = {
    start(order, { at }, { inProgress }) {
        if (!order.clock) {
            order.clock = new Date(at).toISOString();
            order.started = order.started || order.clock;
            order.stage = inProgress || order.stage;
        }
    },
    stop(order, { at, data }) {
        stopClock(order, data.stopped_at || at);
    },
    notes(order, { data }) {
        order.notes = data.add ? [order.notes, data.text].filter(Boolean).join("\n") : data.text;
    },
    material(order, { data }) {
        const { line, name, uom, quantity } = data;
        order.materials = order.materials.filter(({ key }) => key !== line);
        order.materials.push({ key: line, product: name, uom, quantity });
    },
    quantity(order, { data }) {
        order.materials = order.materials.map((line) =>
            line.key === data.line ? { ...line, quantity: data.quantity } : line
        );
    },
    remove(order, { data }) {
        order.materials = order.materials.filter(({ key }) => key !== data.line);
    },
    photo(order, { key, data }) {
        order.photos = order.photos.filter((photo) => photo.key !== data.line);
        order.photos.push({ key: data.line, name: data.name, image: data.small, waits: key });
        order.photos_in_all += 1;
    },
    answer(order, { data }) {
        order.worksheets = order.worksheets.map((sheet) => ({
            ...sheet,
            answers: sheet.answers.map((answer) =>
                answer.id === data.answer ? { ...answer, ...data.values, ...data.shown } : answer
            ),
        }));
    },
    sign(order, { at, data }) {
        stopClock(order, data.stopped_at || at);
        order.signed = true;
        order.signer = data.name;
        order.signed_on = new Date(at).toISOString();
        order.signature = data.small;
    },
    unsign(order) {
        Object.assign(order, { signed: false, signer: "", signed_on: null, signature: null });
    },
    finish(order) {
        Object.assign(order, { closed: true, result: "done" });
    },
    unsigned(order, { at, data }) {
        stopClock(order, data.stopped_at || at);
        Object.assign(order, { closed: true, result: "done" });
    },
    cant_do(order, { at, data }) {
        stopClock(order, data.stopped_at || at);
        Object.assign(order, { closed: true, result: "back" });
    },
};

/** ``entry``: something in the queue. The order itself is not changed. */
export function applyEntry(order, entry, texts) {
    const changed = { ...order };
    DO[entry.kind](changed, entry, texts || {});
    return changed;
}
