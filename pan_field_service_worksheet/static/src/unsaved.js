import { browser } from "@web/core/browser/browser";
import { deserializeDate } from "@web/core/l10n/dates";
import { user } from "@web/core/user";
import { session } from "@web/session";

const DAYS = 30; // of a work order that nobody opened again

/** What is not saved yet, in the browser of who typed it: a phone without a connection
 *  can close the page. By work order and by user. Pictures are too large to keep. */
class Unsaved {
    get prefix() {
        return `pan_worksheet/${session.db || ""}/${user.userId}/`;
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

    clean() {
        const old = Date.now() - DAYS * 24 * 3600 * 1000;
        const { localStorage } = browser;
        const keys = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i));
        for (const key of keys.filter((k) => k?.startsWith("pan_worksheet/"))) {
            try {
                if (!(JSON.parse(localStorage.getItem(key)).at > old)) {
                    localStorage.removeItem(key);
                }
            } catch {
                localStorage.removeItem(key);
            }
        }
    }
}

export const unsaved = new Unsaved();
