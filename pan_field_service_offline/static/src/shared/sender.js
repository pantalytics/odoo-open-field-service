import {
    changeEntry,
    entryDone,
    getMeta,
    readAll,
    saveData,
    setMeta,
    takeEntry,
} from "./store";

/** Sends what waits, one after the other, and reads the work again. The page does this,
 *  the service worker, and My work today in Odoo. */

const FAILS = 3; // then it is this one thing, and not the server
const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("pan_fsm");

export function tellOthers(what = "changed") {
    channel?.postMessage(what);
}

export function onOthers(callback) {
    channel?.addEventListener("message", callback);
    return () => channel?.removeEventListener("message", callback);
}

/** ``{ result }``, or why there is none: ``offline``, ``login``, ``trouble``, ``error``. */
export async function call(route, params, seconds = 30) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), seconds * 1000);
    try {
        const response = await fetch(route, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ jsonrpc: "2.0", method: "call", id: 1, params }),
            signal: stop.signal,
        });
        if (response.status === 413) {
            return { error: { tooLarge: true } };
        }
        if (response.status >= 502) {
            return { offline: true };
        }
        // The page of a hotel to log in on is no answer of ours.
        const answer = await response.json();
        if (answer.jsonrpc !== "2.0") {
            return { offline: true };
        }
        if (answer.error) {
            const { code, data } = answer.error;
            if (data?.name?.endsWith("RequestEntityTooLarge")) {
                return { error: { tooLarge: true } };
            }
            return code === 100 ? { login: true } : { error: data || {} };
        }
        return { result: answer.result };
    } catch {
        return { offline: true };
    } finally {
        clearTimeout(timer);
    }
}

/** One at a time on this phone. Where the browser cannot do that, the server sees twice
 *  the same key. */
function alone(work) {
    const { locks } = navigator;
    return locks ? locks.request("pan_fsm_send", work) : work();
}

/** The first one that may go: what comes after something refused on the same order waits
 *  for the technician, and what somebody is typing for a moment. */
export function nextToSend(entries, now) {
    const held = new Set();
    let wait = null;
    for (const [index, entry] of entries.entries()) {
        if (held.has(entry.order)) {
            continue;
        }
        const isLast = !entries.slice(index + 1).some(({ order }) => order === entry.order);
        if (entry.refused) {
            held.add(entry.order);
        } else if (entry.quiet > now && isLast) {
            wait = Math.min(wait ?? Infinity, entry.quiet - now);
            held.add(entry.order);
        } else {
            return { entry };
        }
    }
    return { wait };
}

async function sendOne(owner, seq) {
    const taken = await takeEntry(seq);
    if (!taken) {
        return {};
    }
    const { entry, file } = taken;
    const { small, shown, ...data } = entry.data; // for the screen only
    if (entry.file && entry.kind === "answer") {
        data.values = { ...data.values, [entry.file]: file };
    } else if (entry.file) {
        data[entry.file] = file;
    }
    const { key, device, order, kind, at, base } = entry;
    const action = { key, device, order, kind, at, base, data, sent: Date.now() };
    const answer = await call("/field-service/action", { owner, action }, 120);
    if (answer.offline || answer.login) {
        return answer;
    }
    if (answer.result?.other) {
        return { other: true };
    }
    if (answer.result?.done) {
        await entryDone(seq, key);
    } else if (answer.result?.refused) {
        const { refused, theirs, gone } = answer.result;
        await changeEntry(seq, { refused, theirs, gone, failed: 0 });
    } else {
        const { tooLarge, name, message } = answer.error || {};
        const failed = entry.failed + 1;
        const isRefused = tooLarge || (name || "").startsWith("odoo.exceptions.");
        if (!isRefused && failed < FAILS) {
            await changeEntry(seq, { failed });
            return { trouble: true };
        }
        const refused = tooLarge ? "large" : (isRefused && message) || "error";
        await changeEntry(seq, { failed: 0, refused });
    }
    tellOthers();
    return { sent: true };
}

/** What came of it: ``login``, ``other``, ``offline``, ``trouble`` or nothing special. */
export async function sendAll(owner) {
    for (;;) {
        const { entries } = await readAll(owner);
        const { entry, wait } = nextToSend(entries, Date.now());
        if (!entry) {
            return { wait };
        }
        const outcome = await sendOne(owner, entry.seq);
        if (outcome.login || outcome.other || outcome.offline || outcome.trouble) {
            return outcome;
        }
    }
}

export function sendAlone(owner) {
    return alone(() => sendAll(owner));
}

/** Send, and then read what the server has now. Who is logged in may be somebody else:
 *  the answer says whose work it is. */
export function sync(owner, { read = true } = {}) {
    return alone(async () => {
        const outcome = owner ? await sendAll(owner) : {};
        if (outcome.offline || outcome.login) {
            return outcome;
        }
        if (!read) {
            return { ...outcome, connected: true };
        }
        const { result, ...failed } = await call("/field-service/data", {});
        if (!result) {
            return { ...failed, denied: failed.error?.name === "odoo.exceptions.AccessError" };
        }
        await setMeta("texts", { texts: result.texts, lang: result.lang });
        const { texts: _texts, ...data } = result;
        await saveData(result.owner, data);
        await setMeta("owner", result.owner);
        tellOthers();
        return { ...outcome, connected: true, owner: result.owner };
    });
}

/** For the service worker, which cannot read cookies. The server checks who it is. */
export async function sendInBackground() {
    const owner = await getMeta("owner");
    let outcome = owner ? await sendAlone(owner) : {};
    while (outcome.wait) {
        // They were still typing when the page closed.
        await new Promise((resolve) => setTimeout(resolve, outcome.wait));
        outcome = await sendAlone(owner);
    }
    if (outcome.offline || outcome.trouble) {
        throw new Error("Later"); // the browser tries again
    }
}
