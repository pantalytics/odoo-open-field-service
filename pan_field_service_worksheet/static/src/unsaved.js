import { browser } from "@web/core/browser/browser";
import { deserializeDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { plain } from "./reading";

const DAYS = 7; // of a work order that nobody opened again

/** Saved after all when the page closed, and not a colleague who answered it. */
export function isPictureSaved({ version, filled_by_id }, before) {
    const by = Array.isArray(filled_by_id) ? filled_by_id[0] : filled_by_id?.id;
    return version !== before && by === user.userId;
}

/** What is not saved yet, in the browser of who typed it: a phone without a connection
 *  can close the page. By work order and by user. Pictures are too large to keep. */
class Unsaved {
    get ofDatabase() {
        return `pan_worksheet/${session.db || ""}/`;
    }

    get prefix() {
        return `${this.ofDatabase}${user.userId}/`;
    }

    read(orderId) {
        try {
            const kept = JSON.parse(browser.localStorage.getItem(this.prefix + orderId));
            return kept?.answers || {};
        } catch {
            return {};
        }
    }

    write(orderId, answers) {
        const key = this.prefix + orderId;
        try {
            if (Object.keys(answers).length) {
                browser.localStorage.setItem(key, JSON.stringify({ at: Date.now(), answers }));
            } else {
                browser.localStorage.removeItem(key);
            }
        } catch {
            // Full or not allowed: then it is on the screen only.
        }
    }

    put(orderId, id, { values, version, raw, question, worksheet }) {
        const kept = { ...values };
        const picture = Boolean(kept.photo || kept.signature);
        delete kept.photo;
        delete kept.signature;
        if (kept.value_date) {
            kept.value_date = kept.value_date.toISODate();
        }
        const answers = this.read(orderId);
        answers[id] = { values: kept, version, raw, picture, question, worksheet };
        this.write(orderId, answers);
    }

    forget(orderId, id) {
        const answers = this.read(orderId);
        if (id in answers) {
            delete answers[id];
            this.write(orderId, answers);
        }
    }

    open(orderId) {
        const answers = this.read(orderId);
        for (const { values } of Object.values(answers)) {
            if (values.value_date) {
                values.value_date = deserializeDate(values.value_date);
            }
        }
        return answers;
    }

    /** What was saved while the page was closing: nobody was there to hear of it. */
    async dropSaved(orm) {
        const { localStorage } = browser;
        const keys = Object.keys(localStorage).filter((key) => key.startsWith(this.prefix));
        const orderIds = keys.map((key) => key.slice(this.prefix.length));
        const kept = Object.fromEntries(orderIds.map((id) => [id, this.read(id)]));
        const ids = Object.values(kept).flatMap((answers) => Object.keys(answers).map(Number));
        if (!ids.length) {
            return;
        }
        const names = Object.values(kept).flatMap((answers) =>
            Object.values(answers).flatMap(({ values }) => Object.keys(values))
        );
        const rows = await orm.silent.read(
            "pan.fsm.worksheet.answer",
            await orm.silent.search("pan.fsm.worksheet.answer", [["id", "in", ids]]),
            [...new Set([...names, "version", "filled_by_id"])]
        );
        const now = Object.fromEntries(rows.map((row) => [row.id, row]));
        for (const [orderId, answers] of Object.entries(kept)) {
            for (const [id, { values, version, raw, picture }] of Object.entries(answers)) {
                const row = now[id];
                const isSaved = Object.entries(values).every(([name, value]) => {
                    const there = row?.[name];
                    return plain(Array.isArray(there) ? { id: there[0] } : there) === plain(value);
                });
                const isPictureLost = picture && row && !isPictureSaved(row, version);
                if (row && isSaved && raw === undefined && !isPictureLost) {
                    this.forget(orderId, id);
                }
            }
        }
    }

    /** What is too old, and what another person of this database left on this phone. */
    clean() {
        const old = Date.now() - DAYS * 24 * 3600 * 1000;
        const { localStorage } = browser;
        const keys = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i));
        for (const key of keys.filter((k) => k?.startsWith("pan_worksheet/"))) {
            try {
                const isOfOther = key.startsWith(this.ofDatabase) && !key.startsWith(this.prefix);
                if (isOfOther || !(JSON.parse(localStorage.getItem(key)).at > old)) {
                    localStorage.removeItem(key);
                }
            } catch {
                localStorage.removeItem(key);
            }
        }
    }
}

export const unsaved = new Unsaved();

// When somebody logs in, not only on a work order.
registry.category("services").add("pan_worksheet_unsaved", {
    dependencies: ["orm"],
    start(env, { orm }) {
        unsaved.clean();
        // Without a connection it stays until the next time.
        unsaved.dropSaved(orm).catch(() => {});
    },
});
