import { reactive } from "@odoo/owl";
import { applyEntry } from "../shared/apply";
import {
    addEntry,
    changeEntry,
    currentOwner,
    dropEntries,
    getMeta,
    keepOnly,
    readAll,
} from "../shared/store";
import { onOthers, sendAlone, sync, tellOthers } from "../shared/sender";
import { setLanguage } from "./format";
import { _t, setTexts } from "./text";

const OFTEN = 30 * 1000; // while something waits
const SELDOM = 5 * 60 * 1000;
const EMPTY = { materials: [], photos: [], worksheets: [], others: [], hours: 0, photos_in_all: 0 };

/** What the screens show and what the buttons do. Everything is on the phone first, and
 *  the server hears of it when it can. */
export class Work {
    constructor() {
        this.timer = null;
        this.running = null;
        this.next = null;
        this.registration = null;
        this.texts = "";
        this.onTexts = () => {};
        this.data = reactive({
            owner: null,
            connected: navigator.onLine,
            login: false,
            denied: false,
            trouble: false,
            busy: false,
            list: null,
            orders: [],
            entries: [],
            others: 0,
            message: null,
            ask: null,
        });
    }

    async start(show) {
        await this.useTexts();
        await this.load();
        this.onTexts = show;
        await show();
        onOthers(() => this.load());
        window.addEventListener("online", () => this.refresh());
        window.addEventListener("offline", () => (this.data.connected = false));
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") {
                this.load().then(() => this.refresh());
            }
        });
        navigator.storage?.persist?.().catch(() => {});
        this.listen();
        this.refresh();
    }

    async listen() {
        try {
            this.registration = await navigator.serviceWorker.register("/field-service/sw.js", {
                scope: "/field-service/",
            });
        } catch {
            // No https, or no service workers: with a connection it works all the same.
        }
    }

    async useTexts() {
        const { texts, lang } = (await getMeta("texts").catch(() => null)) || {};
        const now = JSON.stringify(texts || {});
        setTexts(texts);
        setLanguage({ ...this.data.list, lang });
        if (now !== this.texts) {
            this.texts = now;
            this.onTexts();
        }
    }

    /** From the phone. Another one can be logged in since. */
    async load() {
        const owner = currentOwner();
        await keepOnly(owner);
        const { list, orders, entries, others } = owner
            ? await readAll(owner)
            : { orders: [], entries: [], others: (await readAll("")).others };
        const texts = { inProgress: list?.in_progress };
        const known = new Map(orders.map((order) => [order.id, order]));
        for (const entry of entries) {
            const order = known.get(entry.order) || {
                ...EMPTY,
                id: entry.order,
                name: entry.name,
                base: entry.base,
                isGone: true,
            };
            known.set(entry.order, applyEntry(order, entry, texts));
        }
        if (list) {
            setLanguage(list);
        }
        Object.assign(this.data, {
            owner,
            list: list || null,
            orders: [...known.values()],
            entries,
            others,
        });
    }

    /** Send what waits and read the work. While one runs there is one more at most: the
     *  first may have begun without a connection, or before the last change. */
    refresh() {
        if (this.running) {
            this.next ||= this.running
                .catch(() => {})
                .then(() => {
                    this.next = null;
                    return this.refresh();
                });
            return this.next;
        }
        this.running = this.exchange().finally(() => (this.running = null));
        return this.running;
    }

    async exchange() {
        this.data.busy = true;
        let outcome = { offline: true };
        try {
            outcome = await sync(this.data.owner);
            await this.useTexts();
        } finally {
            this.heard(outcome);
            await this.load();
            this.data.busy = false;
            this.later(outcome);
        }
    }

    heard({ offline, login, denied, trouble }) {
        Object.assign(this.data, {
            connected: !offline,
            login: Boolean(login),
            denied: Boolean(denied),
            trouble: Boolean(trouble),
        });
    }

    later({ wait }) {
        clearTimeout(this.timer);
        const waits = this.data.entries.some((entry) => !entry.refused);
        const pause = wait ? wait + 100 : waits ? OFTEN : SELDOM;
        this.timer = setTimeout(() => this.send(), pause);
    }

    /** Only what waits, and the work when there was something. */
    async send() {
        if (this.running || document.visibilityState === "hidden") {
            return this.later({});
        }
        const had = this.data.entries.length;
        if (!had) {
            return this.refresh();
        }
        const outcome = await sendAlone(this.data.owner);
        this.heard(outcome);
        await this.load();
        if (outcome.other || (!outcome.offline && !outcome.login && !this.data.entries.length)) {
            return this.refresh();
        }
        this.later(outcome);
    }

    /** ``entry``: kind, data, file, quiet and label. See addEntry. */
    async add(order, entry, same) {
        try {
            await addEntry(this.data.owner, order, entry, same);
        } catch {
            this.say(_t("This phone is full. It was not kept."), "danger");
            return false;
        }
        await this.load();
        tellOthers();
        if (!this.data.connected) {
            this.registration?.sync?.register("pan-fsm-send").catch(() => {});
        }
        this.later({ wait: entry.quiet || 1 });
        return true;
    }

    /** False when it may be on the server already. */
    async drop(keys) {
        const gone = await dropEntries(keys);
        await this.load();
        tellOthers();
        this.later({ wait: 1 });
        return gone;
    }

    async again(entry, data = {}) {
        const changes = { refused: null, theirs: null, tried: false, data };
        await changeEntry(entry.seq, changes);
        await this.load();
        await this.refresh();
    }

    order(id) {
        return this.data.orders.find((order) => order.id === id);
    }

    entriesOf(id) {
        return this.data.entries.filter((entry) => entry.order === id);
    }

    say(text, kind = "warning") {
        const message = { text, kind };
        this.data.message = message;
        setTimeout(() => {
            if (this.data.message?.text === text) {
                this.data.message = null;
            }
        }, 6000);
    }

    /** What they fill in, "" when there is nothing to fill in, or null. */
    ask(question) {
        return new Promise((resolve) => {
            this.data.ask = {
                ...question,
                answer: (value) => {
                    this.data.ask = null;
                    resolve(value);
                },
            };
        });
    }
}
