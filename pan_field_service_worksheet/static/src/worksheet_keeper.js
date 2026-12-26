import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { bothNumbers, plain, readText } from "./reading";
import { changedNames, missingText, removedTexts } from "./messages";
import { isPictureSaved, unsaved } from "./unsaved";

import { reactive, toRaw } from "@odoo/owl";

const NAME = "pan_worksheet_answer_ids";

/**
 * The answers of the work order on the screen that are not saved yet.
 *
 * One per form and not per component: a page of a notebook that is not shown has none, and
 * a save goes on. Every change says from which version of the answer it started. The server
 * writes nothing over what somebody else changed after that; here they read it and choose.
 */
class Keeper {
    constructor(model, services) {
        Object.assign(this, services);
        this.model = model;
        this.orderId = undefined;
        // By id of an answer. A change makes a new entry, so a save knows its own.
        this.entries = {}; // {values, version, before, raw, question, worksheet}
        this.sent = null;
        this.checking = Promise.resolve(true);
        this.lost = false; // the connection
        // Not on the record yet: a save on its way brings new records.
        this.waiting = reactive({});
        this.state = reactive({ raw: {}, theirs: {}, marked: false });
        const { hooks } = toRaw(model);
        const { onWillSaveRecord, onRecordSaved } = hooks;
        hooks.onWillSaveRecord = (record, changes) =>
            this.beforeSave(record, changes) ? onWillSaveRecord(record, changes) : false;
        hooks.onRecordSaved = async (record, changes) => {
            await onRecordSaved(record, changes);
            this.lost = false;
            if (this.sent) {
                this.sent.isSaved = true;
            }
            // It never fails: who waits for it looks at what is true then. The error itself
            // goes to Odoo, which says that the connection is lost.
            this.checking = this.afterSave().catch((error) => {
                Promise.reject(error);
                return true;
            });
        };
    }

    get record() {
        return this.model.root;
    }

    get answers() {
        return this.record.data[NAME]?.records || [];
    }

    find(id) {
        return this.answers.find((answer) => answer.resId === Number(id));
    }

    values(answer) {
        return { ...answer.data, ...this.waiting[answer.resId] };
    }

    isAnswered(values) {
        switch (values.question_type) {
            case "heading":
                return true;
            case "check":
                return values.value_check;
            case "number":
                return values.number_filled;
            case "date":
                return values.value_date;
            case "choice":
                return values.choice_id;
            case "photo":
                return values.photo;
            case "signature":
                return values.signature && values.signature_name;
        }
        return (values.value_text || "").trim();
    }

    /** As the server does. */
    isMissing(values) {
        return !this.isAnswered(values) && Boolean(values.required || values.signature);
    }

    /** It stays only when something is lost, or has to be done again. */
    say(message, options = {}) {
        this.closeSaid?.[message]?.(); // not twice under each other
        const close = this.notification.add(message, { type: "warning", sticky: true, ...options });
        this.closeSaid = { ...this.closeSaid, [message]: close };
    }

    // Filling in

    /** ``raw``: what is typed when it is no number. Then the answer is what it was. */
    put(id, changes, raw) {
        const { data } = this.find(id);
        const { value_number, number_filled } = data;
        const entry = this.entries[id] || {
            values: {},
            version: data.version,
            before: { value_number, number_filled },
            question: data.name,
            worksheet: data.worksheet_id.display_name,
        };
        const values = { ...entry.values, ...(raw === undefined ? changes : entry.before) };
        this.entries[id] = { ...entry, values, raw };
        if (raw === undefined) {
            delete this.state.raw[id];
        } else {
            this.state.raw[id] = raw;
        }
        unsaved.put(this.orderId, id, this.entries[id]);
        return this.apply(id);
    }

    async apply(id) {
        const { values, version } = this.entries[id];
        this.waiting[id] = { ...values, version };
        await this.settle();
    }

    async settle() {
        await this.model.mutex.getUnlockedDef();
        await this.applyNow();
    }

    async applyNow() {
        const updates = Object.entries(this.waiting).map(async ([id, changes]) => {
            const answer = this.find(id);
            await answer?.update({ ...changes });
            if (this.waiting[id] === changes && toRaw(this.find(id)) === toRaw(answer)) {
                delete this.waiting[id];
            }
        });
        await Promise.all(updates);
    }

    /** The browser said it sent everything when the page was to close, and it stayed. */
    again() {
        return Promise.all(Object.keys(this.entries).map((id) => this.find(id) && this.apply(id)));
    }

    drop(id) {
        delete this.entries[id];
        delete this.waiting[id];
        delete this.state.raw[id];
        unsaved.forget(this.orderId, id);
    }

    /** After Discard. */
    prune() {
        if (this.sent || this.isClosing) {
            return;
        }
        for (const id of Object.keys(this.entries)) {
            if (!this.waiting[id] && !this.find(id)?.dirty) {
                this.drop(id);
            }
        }
    }

    // Opening a work order

    open(readonly) {
        const orderId = this.record.resId;
        if (this.orderId === orderId) {
            return this.prune();
        }
        this.orderId = orderId;
        this.entries = {};
        for (const all of [this.waiting, this.state.raw, this.state.theirs]) {
            Object.keys(all).forEach((id) => delete all[id]);
        }
        this.state.marked = false;
        if (orderId && Object.keys(unsaved.read(orderId)).length) {
            return this.compareKept(orderId, readonly);
        }
    }

    /** Odoo opens a form with what the browser remembers of it: read it first. */
    async compareKept(orderId, readonly) {
        try {
            await this.record.load();
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
        }
        if (this.orderId === orderId && this.record.resId === orderId) {
            const typed = new Set(Object.keys(this.entries));
            this.putBack(readonly || this.record._isReadonly(NAME), typed);
            this.again();
        }
    }

    /** ``typed``: what they typed while it was read. */
    putBack(readonly, typed) {
        const back = [];
        const gone = [];
        const pictures = [];
        for (const [id, kept] of Object.entries(unsaved.open(this.orderId))) {
            if (typed.has(id)) {
                continue;
            }
            const answer = this.find(id);
            const { values, version, raw, picture, question } = kept;
            const same = Object.keys(values).every(
                (name) => answer && plain(values[name]) === plain(answer.data[name])
            );
            const text = raw || (answer && readText(answer, values)) || values.value_text;
            const isNewer = answer && !readonly && !same && answer.data.version !== version;
            if (isNewer) {
                this.state.theirs[id] = { values, raw };
                continue;
            }
            unsaved.forget(this.orderId, id);
            if (!answer || (readonly && !same)) {
                gone.push(text ? `${question}: ${text}` : question);
            } else if (picture && !isPictureSaved(answer.data, version)) {
                pictures.push(question);
            }
            if (!answer || readonly || (same && raw === undefined)) {
                continue;
            }
            back.push(question);
            this.put(id, values, raw);
        }
        if (back.length) {
            const message = _t("Not saved yet, and put back: %s", back.join(", "));
            this.say(message, { type: "info", sticky: false, autocloseDelay: 8000 });
        }
        if (pictures.length) {
            this.say(_t("Not saved, make it again: %s", pictures.join(", ")));
        }
        if (gone.length) {
            this.say(_t("Not saved: %s", gone.join(", ")));
        }
    }

    // Saving

    beforeSave(record, changes) {
        this.prune();
        const wrong = Object.keys(this.state.raw);
        if (wrong.length) {
            const lines = wrong.map((id) => {
                const value = this.state.raw[id];
                const question = this.find(id)?.data.name;
                const both = bothNumbers(value);
                return both
                    ? _t("%(question)s, %(value)s: is this %(one)s or %(other)s?", { question, value, ...both })
                    : _t("%(question)s: %(value)s is not a number.", { question, value });
            });
            this.say(lines.join(" "), { type: "danger", sticky: false });
            this.show(wrong[0]);
            return false;
        }
        if (changes.signature && !this.mayGoOn()) {
            return false;
        }
        if (record.resId && NAME in record.data) {
            changes.pan_worksheet_seen = Object.fromEntries(
                this.answers.map((answer) => [answer.resId, this.values(answer).version])
            );
        }
        const sent = {
            orderId: record.resId,
            order: record.data.display_name || record.data.name,
            entries: { ...this.entries },
            seen: changes.signature && this.answers.map(({ data, resId }) => ({ ...data, resId })),
        };
        this.sent = sent;
        this.model.mutex.getUnlockedDef().then(() => {
            if (this.sent === sent && !sent.isSaved) {
                this.sent = null; // refused, or no connection
            }
        });
        return true;
    }

    /** What the server did with it. False when somebody has to read something first. */
    async afterSave() {
        const { sent } = this;
        await this.model.mutex.getUnlockedDef();
        if (this.sent !== sent || !sent) {
            return true;
        }
        await this.settle(); // what they typed meanwhile
        try {
            return await this.compare(sent);
        } finally {
            if (this.sent === sent) {
                this.sent = null;
            }
        }
    }

    async compare({ orderId, order, entries, seen }) {
        const here = () => this.record.resId === orderId && this.orderId === orderId;
        const ids = Object.keys(entries);
        const now = {};
        // Somebody who leaves saves without reading it again.
        const isRead =
            !this.isLeaving &&
            ids.every(
                (id) => !this.find(id) || this.find(id).data.version !== entries[id].version
            );
        if (here() && isRead) {
            for (const id of ids.filter((id) => this.find(id))) {
                const { version, filled_by_id } = this.find(id).data;
                now[id] = { version, by: filled_by_id && filled_by_id.id };
            }
        } else if (ids.length) {
            const rows = await this.orm.searchRead(
                "pan.fsm.worksheet.answer",
                [["id", "in", ids.map(Number)]],
                ["version", "filled_by_id"]
            );
            for (const { id, version, filled_by_id } of rows) {
                now[id] = { version, by: filled_by_id && filled_by_id[0] };
            }
        }
        const theirs = [];
        const gone = [];
        for (const id of ids) {
            const { values, version } = entries[id];
            const { data } = this.find(id) || {};
            const isNewer =
                now[id] && now[id].version !== version && now[id].by !== user.userId;
            const same = Object.keys(values).every((k) => plain(values[k]) === plain(data?.[k]));
            if (!now[id]) {
                gone.push(id);
            } else if (isNewer && !(here() && isRead && same)) {
                theirs.push(id);
                continue;
            }
            if (this.entries[id] === entries[id]) {
                delete this.entries[id];
            }
            if (!here() || !this.entries[id]) {
                unsaved.forget(orderId, id);
            }
        }
        if (gone.length) {
            this.sayRemoved(gone, entries);
        }
        if (!here()) {
            if (theirs.length) {
                this.say(_t("%s: somebody else changed the same answer. Yours was not saved.", order));
            }
            return true;
        }
        if (!isRead && (theirs.length || seen)) {
            if (this.isLeaving && !this.record.dirty) {
                await this.record.load();
            } else {
                // Only the answers: what they typed since, their name too, stays.
                await this.settle();
                await Promise.all(theirs.map((id) => this.find(id)?.load()));
            }
        }
        for (const id of theirs.filter((id) => this.entries[id])) {
            this.state.theirs[id] = this.entries[id];
            delete this.entries[id];
            delete this.state.raw[id];
        }
        if (seen && !this.record.data.signature) {
            const names = changedNames(seen, this.answers).join(", ");
            this.say(_t("Changed by somebody else: %s. Let the customer sign again.", names));
            this.mayGoOn();
            return false;
        }
        if (theirs.length) {
            this.isChosen();
        }
        return !theirs.length;
    }

    sayRemoved(ids, entries) {
        for (const text of removedTexts(ids.map((id) => entries[id]))) {
            this.say(text);
        }
    }

    // Changed by somebody else

    /** On purpose now: it starts from what they read here. */
    useMine(id) {
        const { values, raw } = this.state.theirs[id];
        delete this.state.theirs[id];
        return this.put(id, values, raw);
    }

    useTheirs(id) {
        delete this.state.theirs[id];
        if (!this.entries[id]) {
            unsaved.forget(this.orderId, id);
        }
    }

    /** Whether they chose between theirs and their own everywhere. */
    isChosen() {
        const open = this.answers.filter(({ resId }) => this.state.theirs[resId]);
        if (open.length) {
            const names = open.map(({ data }) => data.name).join(", ");
            this.say(_t("Choose which answer stays: %s", names), { sticky: false });
            this.show(open[0].resId);
        }
        return !open.length;
    }

    // Before signing

    /** The office can have put another worksheet on it since: then its questions come on
     *  the screen. Only then, for a name that is typed now would go. */
    async readNew() {
        const domain = [["order_id", "=", this.record.resId]];
        const ids = await this.orm.search("pan.fsm.worksheet.answer", domain);
        const here = new Set(this.answers.map((answer) => answer.resId));
        if (ids.length !== here.size || ids.some((id) => !here.has(id))) {
            await this.record.load();
        }
    }

    mayGoOn() {
        const missing = this.answers.filter((a) => this.isMissing(this.values(a)));
        this.state.marked = missing.length > 0;
        if (!this.isChosen()) {
            return false;
        }
        if (missing.length) {
            this.say(_t("Answer these questions first. %s", missingText(missing)), {
                type: "danger",
                sticky: false,
            });
            this.show(missing[0].resId);
        }
        return !missing.length;
    }

    show(id) {
        browser.setTimeout(() => {
            const el = document.querySelector(`.o_pan_answer[data-id="${id}"]`);
            el?.scrollIntoView({ block: "center" });
        }, 100);
    }

    // Without a connection

    onResponse(error) {
        if (error instanceof ConnectionLostError && Object.keys(this.entries).length) {
            this.lost = true;
            this.retry();
        }
    }

    retry(delay = 3000) {
        browser.clearTimeout(this.timer);
        this.timer = browser.setTimeout(async () => {
            try {
                await rpc("/web/webclient/version_info", {}, { silent: true });
            } catch {
                return this.retry(Math.min(delay * 1.5, 30000));
            }
            this.lost = false;
            if (Object.keys(this.entries).length) {
                await this.record.save();
            }
        }, delay);
    }

    stop() {
        browser.clearTimeout(this.timer);
    }

    get wouldBeLost() {
        const isAny = Object.keys(this.entries).length > 0;
        const isWrong = Object.keys(this.state.raw).length > 0;
        return isAny && (this.lost || isWrong || !browser.navigator.onLine);
    }
}

const keepers = new WeakMap();

export function keeperOf(model, services) {
    const key = toRaw(model);
    if (!keepers.has(key)) {
        keepers.set(key, new Keeper(model, services));
    }
    return keepers.get(key);
}
