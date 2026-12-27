import { applyEntry } from "./apply";

/** What is on the phone: the orders that were taken along, and what was done to them and
 *  is not sent yet. By owner: the user of a database, as the server marks them. */

const DATABASE = "pan_field_service_offline";
const OWNER = "pan_fsm_owner";
const OLD = 14 * 24 * 3600 * 1000; // the orders of who did not come back
const STORES = ["meta", "orders", "lists", "queue", "files"];

let opened;

function openDatabase() {
    opened ||= new Promise((resolve, reject) => {
        const request = indexedDB.open(DATABASE, 1);
        // Another version only adds: what waits in the queue stays.
        request.onupgradeneeded = () => {
            const db = request.result;
            db.createObjectStore("meta");
            db.createObjectStore("orders", { keyPath: ["owner", "id"] });
            db.createObjectStore("lists", { keyPath: "owner" });
            db.createObjectStore("queue", { keyPath: "seq", autoIncrement: true });
            db.createObjectStore("files");
        };
        request.onsuccess = () => {
            const db = request.result;
            db.onversionchange = () => {
                db.close();
                opened = null;
            };
            db.onclose = () => (opened = null);
            resolve(db);
        };
        request.onerror = () => {
            opened = null;
            reject(request.error);
        };
    });
    return opened;
}

const asked = (request) =>
    new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });

/** All of it or nothing, and one after the other, also between tabs. */
async function transaction(mode, work) {
    const db = await openDatabase();
    const tx = db.transaction(STORES, mode);
    const done = new Promise((resolve, reject) => {
        tx.oncomplete = resolve;
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error || new Error("Aborted"));
    });
    done.catch(() => {});
    const stores = Object.fromEntries(STORES.map((name) => [name, tx.objectStore(name)]));
    let result;
    try {
        result = await work(stores);
    } catch (error) {
        try {
            tx.abort();
        } catch {
            // It was over already.
        }
        throw error;
    }
    await done;
    return result;
}

const ofOwner = (owner) => IDBKeyRange.bound([owner, 0], [owner, Infinity]);

async function queueOf(queue, owner) {
    return (await asked(queue.getAll())).filter((entry) => entry.owner === owner);
}

export function newKey() {
    if (crypto.randomUUID) {
        return crypto.randomUUID();
    }
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Whose phone this is now, by the last answer of the server. Without a connection too. */
export function currentOwner() {
    const found = document.cookie.match(new RegExp(`(?:^|; )${OWNER}=([^;]*)`));
    return found && found[1] !== "-" ? found[1] : null;
}

export function getMeta(name) {
    return transaction("readonly", ({ meta }) => asked(meta.get(name)));
}

export function setMeta(name, value) {
    return transaction("readwrite", ({ meta }) => asked(meta.put(value, name)));
}

/** The orders of everybody else go, and those that are too old. What was not sent stays,
 *  until the one who did it logs in again. */
export function keepOnly(owner) {
    return transaction("readwrite", async ({ orders, lists }) => {
        const old = Date.now() - OLD;
        for (const list of await asked(lists.getAll())) {
            if (list.owner !== owner || list.at < old) {
                lists.delete(list.owner);
                orders.delete(ofOwner(list.owner));
            }
        }
    });
}

/** ``orders`` as they were read, and ``entries``: what waits. */
export function readAll(owner) {
    return transaction("readonly", async ({ orders, lists, queue }) => {
        const all = await asked(queue.getAll());
        const entries = all.filter((entry) => entry.owner === owner);
        return {
            list: await asked(lists.get(owner)),
            orders: (await asked(orders.getAll(ofOwner(owner)))).map(({ data }) => data),
            entries,
            others: all.length - entries.length,
        };
    });
}

export function countEntries(owner) {
    return transaction("readonly", async ({ queue }) => (await queueOf(queue, owner)).length);
}

/** An order with something in the queue stays as it was when that was done: the server
 *  compares with it what somebody else changed. */
export function saveData(owner, data) {
    const { orders: fresh, ...list } = data;
    return transaction("readwrite", async ({ orders, lists, queue }) => {
        const busy = new Set((await queueOf(queue, owner)).map((entry) => entry.order));
        const there = await asked(orders.getAll(ofOwner(owner)));
        const kept = new Set(there.map(({ id }) => id).filter((id) => busy.has(id)));
        for (const { id } of there) {
            if (!kept.has(id)) {
                orders.delete([owner, id]);
            }
        }
        for (const order of fresh) {
            if (!kept.has(order.id)) {
                orders.put({ owner, id: order.id, data: order });
            }
        }
        lists.put({ ...list, owner, at: Date.now() });
    });
}

/** Put something in the queue. ``same`` finds an earlier one that this one replaces, as
 *  long as nobody tried to send it: the server may have that one. */
export function addEntry(owner, order, { kind, data, file, quiet, label }, same) {
    return transaction("readwrite", async ({ orders, queue, files, meta }) => {
        const at = Date.now();
        const mine = (await queueOf(queue, owner)).filter((entry) => entry.order === order.id);
        const earlier = same && mine.find((e) => e.kind === kind && !e.tried && same(e.data));
        const later = earlier && mine.some((e) => e.seq > earlier.seq && e.kind === "sign");
        if (earlier && !later) {
            const { was } = earlier.data; // before the first of them
            earlier.data = { ...earlier.data, ...data, was, values: merged(earlier.data, data) };
            Object.assign(earlier, { at, label, quiet: quiet ? at + quiet : 0 });
            if (file !== undefined) {
                putFile(files, earlier, file);
            }
            queue.put(earlier);
            return earlier.key;
        }
        const kept = await asked(orders.get([owner, order.id]));
        const entry = {
            key: newKey(),
            owner,
            kind,
            data,
            label,
            at,
            order: order.id,
            name: order.name,
            base: (kept?.data || order).base,
            device: await asked(meta.get("device")),
            quiet: quiet ? at + quiet : 0,
            tried: false,
            failed: 0,
        };
        if (!entry.device) {
            entry.device = newKey();
            meta.put(entry.device, "device");
        }
        if (file !== undefined) {
            putFile(files, entry, file);
        }
        queue.add(entry);
        return entry.key;
    });
}

function merged(before, now) {
    return now.values && { ...before.values, ...now.values };
}

/** A picture is large: it is read only to send it. ``file``: its name and what is in it. */
function putFile(files, entry, file) {
    if (file && file.value) {
        entry.file = file.name;
        files.put(file.value, entry.key);
    } else {
        delete entry.file;
        files.delete(entry.key);
    }
}

export function readFile(key) {
    return transaction("readonly", ({ files }) => asked(files.get(key)));
}

/** From here on the server may have it, so it stays as it is until there is an answer. */
export function takeEntry(seq) {
    return transaction("readwrite", async ({ queue, files }) => {
        const entry = await asked(queue.get(seq));
        if (!entry || entry.refused) {
            return null;
        }
        entry.tried = true;
        queue.put(entry);
        return { entry, file: entry.file && (await asked(files.get(entry.key))) };
    });
}

/** It is on the server: the copy of the order here gets it too. */
export function entryDone(seq, key) {
    return transaction("readwrite", async ({ orders, lists, queue, files }) => {
        const entry = await asked(queue.get(seq));
        if (!entry || entry.key !== key) {
            return;
        }
        const kept = await asked(orders.get([entry.owner, entry.order]));
        if (kept) {
            const list = await asked(lists.get(entry.owner));
            const texts = { inProgress: list?.in_progress };
            orders.put({ ...kept, data: applyEntry(kept.data, entry, texts) });
        }
        queue.delete(seq);
        files.delete(entry.key);
    });
}

export function changeEntry(seq, changes) {
    return transaction("readwrite", async ({ queue }) => {
        const entry = await asked(queue.get(seq));
        if (entry) {
            queue.put({ ...entry, ...changes, data: { ...entry.data, ...changes.data } });
        }
    });
}

/** Only what nobody tried to send, or what the server refused. */
export function dropEntries(keys) {
    return transaction("readwrite", async ({ queue, files }) => {
        let left = 0;
        for (const entry of await asked(queue.getAll())) {
            if (!keys.includes(entry.key)) {
                continue;
            }
            if (entry.tried && !entry.refused) {
                left += 1;
                continue;
            }
            queue.delete(entry.seq);
            files.delete(entry.key);
        }
        return left === 0;
    });
}
