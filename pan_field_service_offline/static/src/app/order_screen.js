import { Component, useState } from "@odoo/owl";
import { isAnswered, isMissing, shownAnswers } from "@pan_field_service/shared/answers";
import { newKey, readFile } from "../shared/store";
import { isForgotten, readNumber, showHours, showMoment, showNumber, showTime } from "./format";
import { imageUrl, photoOf } from "./photo";
import { answerText, Question } from "./question";
import { Pad, TextBox } from "./small";
import { _t } from "./text";

const TYPING = 1500;
const MOST = 30; // products in the list at once

/** One order, in the order of the screen of the work order on a phone. */
export class OrderScreen extends Component {
    static template = "pan_field_service_offline.OrderScreen";
    static components = { Pad, Question, TextBox };
    static props = { work: Object, id: Number, back: Function };

    setup() {
        this.work = this.props.work;
        this.data = useState(this.work.data);
        this.state = useState({
            isSigning: false,
            isAdding: false,
            search: "",
            extra: "",
            marked: [],
            wrong: {},
        });
        Object.assign(this, { imageUrl, showHours, showMoment, showNumber, showTime });
    }

    get order() {
        return this.data.orders.find((order) => order.id === this.props.id);
    }

    get entries() {
        return this.data.entries.filter((entry) => entry.order === this.props.id);
    }

    get refused() {
        return this.entries.filter((entry) => entry.refused);
    }

    get phoneLink() {
        return `tel:${this.order.phone.replace(/[^\d+*#]/g, "")}`;
    }

    /** Of somebody else by now: only what was done here is left of it. */
    get isLost() {
        return this.order.isGone || this.refused.some((entry) => entry.gone);
    }

    get readonly() {
        const { closed, signed } = this.order;
        return Boolean(closed || signed);
    }

    /** What the technician did, to read back when the server does not take it. */
    label(entry) {
        const { kind, data, at } = entry;
        const moment = showMoment(data.stopped_at || at);
        const texts = {
            start: () => _t("Start"),
            stop: () => _t("Stop"),
            notes: () => _t("What was done"),
            material: () => `${data.name}: ${showNumber(data.quantity)}`,
            quantity: () => `${data.name}: ${showNumber(data.quantity)}`,
            remove: () => `${data.name}: ${_t("Remove")}`,
            photo: () => _t("Photo"),
            answer: () => data.question,
            sign: () => _t("Customer signature"),
            unsign: () => _t("Remove signature"),
            finish: () => _t("Finish"),
            unsigned: () => _t("Finish without signature"),
            cant_do: () => _t("Can't do"),
        };
        return `${texts[kind]()}, ${moment}`;
    }

    /** The words themselves, to copy. */
    words(entry) {
        const { kind, data } = entry;
        const texts = {
            notes: data.text,
            sign: data.name,
            photo: data.name,
            unsigned: data.reason,
            cant_do: data.reason,
            answer: data.said,
        };
        return texts[kind] || "";
    }

    reason(entry) {
        const texts = {
            error: _t("The server had a problem with this."),
            large: _t("This is too large to send."),
        };
        return texts[entry.refused] || entry.refused;
    }

    add(kind, data = {}, options = {}, same) {
        return this.work.add(this.order, { kind, data, ...options }, same);
    }

    // The clock

    async start() {
        if (this.data.pressed.clock) {
            return;
        }
        const busy = this.data.orders.find(({ clock, id }) => clock && id !== this.props.id);
        if (busy) {
            return this.work.say(_t("You are still working on %s. Stop that first.", busy.name));
        }
        if (this.order.no_start) {
            return this.work.say(this.order.no_start);
        }
        await this.add("start");
    }

    /** Since when nobody stopped it: ask. ``null``: they went back. */
    async stoppedAt() {
        const { clock } = this.order;
        if (!clock || !isForgotten(clock, Date.now())) {
            return {};
        }
        const stopped_at = await this.work.ask({
            title: _t("When did you stop?"),
            text: `${_t("Started on")} ${showMoment(clock)}`,
            input: "moment",
            after: Date.parse(clock),
            missing: _t("Fill in when you stopped."),
            ok: _t("Stop"),
        });
        return stopped_at && { stopped_at };
    }

    async stop() {
        if (this.data.pressed.clock) {
            return;
        }
        const data = await this.stoppedAt();
        if (data) {
            await this.add("stop", data);
        }
    }

    // What was done

    onNotes(text) {
        this.add("notes", { text }, { quiet: TYPING }, () => true);
    }

    async addNotes() {
        const text = this.state.extra.trim();
        if (text && (await this.add("notes", { text, add: true }))) {
            this.state.extra = "";
        }
    }

    // Materials

    get found() {
        const words = this.state.search.toLowerCase().split(/\s+/).filter(Boolean);
        const { company } = this.order;
        return (this.data.list?.products || [])
            .filter((product) => !product.company || product.company === company)
            .filter(({ name }) => words.every((word) => name.toLowerCase().includes(word)))
            .slice(0, MOST);
    }

    get isPartOfProducts() {
        const { products, products_in_all } = this.data.list || {};
        return products && products.length < products_in_all;
    }

    async pick({ id, name, uom }) {
        const data = { line: newKey(), product: id, name, uom, quantity: 1 };
        if (await this.add("material", data, { quiet: TYPING })) {
            Object.assign(this.state, { isAdding: false, search: "" });
        }
    }

    setQuantity(line, quantity) {
        const isLine = (data) => data.line === line.key;
        const added = this.entries.find(
            ({ kind, tried, data }) => kind === "material" && !tried && isLine(data)
        );
        const kind = added ? "material" : "quantity";
        const data = { line: line.key, name: line.product, quantity };
        if (!added) {
            data.was = line.quantity;
        }
        return this.add(kind, data, { quiet: TYPING }, isLine);
    }

    step(line, by) {
        this.setQuantity(line, Math.max(0, line.quantity + by));
    }

    onQuantity(line, text) {
        const quantity = readNumber(text);
        const isWrong = quantity === undefined || quantity < 0;
        this.setWrong(`line-${line.key}`, isWrong);
        if (!isWrong) {
            this.setQuantity(line, quantity);
        }
    }

    async removeLine(line) {
        this.setWrong(`line-${line.key}`, false);
        const here = this.entries.filter(({ data }) => data.line === line.key);
        const isNew = here.some(({ kind }) => kind === "material");
        const keys = here.map(({ key }) => key);
        if (keys.length && (await this.work.drop(keys)) && isNew) {
            return;
        }
        const left = this.order.materials.find(({ key }) => key === line.key);
        if (left) {
            await this.add("remove", { line: line.key, name: left.product, was: left.quantity });
        }
    }

    // Photos

    async onPhotos(ev) {
        const files = [...ev.target.files];
        ev.target.value = "";
        for (const file of files) {
            let photo;
            try {
                photo = await photoOf(file);
            } catch {
                this.work.say(_t("This photo cannot be used."));
                continue;
            }
            const data = { line: newKey(), name: "", small: photo.small };
            await this.add("photo", data, { file: { name: "image", value: photo.large } });
        }
    }

    isNewPhoto(photo) {
        return this.entries.some(({ data, tried }) => data.line === photo.key && !tried);
    }

    removePhoto(photo) {
        this.work.drop([photo.waits]);
    }

    // Worksheets

    shown(sheet) {
        return shownAnswers(sheet.answers);
    }

    done(sheet) {
        const asked = this.shown(sheet).filter((answer) => answer.question_type !== "heading");
        const done = asked.filter(isAnswered);
        return `${done.length}/${asked.length}`;
    }

    setWrong(name, isWrong) {
        if (isWrong) {
            this.state.wrong[name] = true;
        } else if (name in this.state.wrong) {
            delete this.state.wrong[name];
        }
    }

    onAnswer(answer, values, { quiet, file, shown } = {}) {
        const said = answerText({ ...answer, ...values, ...shown });
        const data = {
            answer: answer.id,
            version: answer.version,
            question: answer.name,
            values,
            shown,
            said,
        };
        return this.add("answer", data, { quiet, file }, (old) => old.answer === answer.id);
    }

    /** Before somebody signs or finishes: the questions that have to be answered. */
    isFilledIn() {
        const answers = this.order.worksheets.flatMap((sheet) => this.shown(sheet));
        const missing = answers.filter(isMissing);
        this.state.marked = missing.map(({ id }) => id);
        if (Object.keys(this.state.wrong).length) {
            this.work.say(_t("One of the numbers is not a number."));
            return false;
        }
        if (missing.length) {
            const names = missing.map(({ name }) => name).join(", ");
            this.work.say(`${_t("Answer these questions first")}: ${names}`);
            const [{ id }] = missing;
            document.querySelector(`[data-answer="${id}"]`)?.scrollIntoView({ block: "center" });
            return false;
        }
        return true;
    }

    // The signature, and the end of it

    async sign() {
        if (!this.isFilledIn()) {
            return;
        }
        // The time first: that is what they sign for.
        const data = await this.stoppedAt();
        if (!data) {
            return;
        }
        // Not when Start was tapped just now.
        if (this.order.clock && !(await this.add("stop", data))) {
            return;
        }
        this.state.isSigning = true;
    }

    async onSigned({ name, picture }) {
        const file = { name: "signature", value: picture };
        if (await this.add("sign", { name, small: picture }, { file })) {
            this.state.isSigning = false;
        }
    }

    async unsign() {
        const waits = this.entries.find(({ kind }) => kind === "sign");
        if (!waits || !(await this.work.drop([waits.key]))) {
            await this.add("unsign");
        }
    }

    async finish() {
        if (!this.order.signed) {
            const text = _t("Let the customer sign and fill in the name before you finish.");
            return this.work.say(text);
        }
        if (await this.add("finish")) {
            this.props.back();
        }
    }

    async close(kind, title, missing) {
        const stopped = await this.stoppedAt();
        if (!stopped) {
            return;
        }
        const reason = await this.work.ask({
            title,
            text: _t("Why?"),
            input: "text",
            missing,
            ok: title,
        });
        if (reason && (await this.add(kind, { ...stopped, reason }))) {
            this.props.back();
        }
    }

    finishUnsigned() {
        if (this.isFilledIn()) {
            const missing = _t("Fill in why there is no signature.");
            this.close("unsigned", _t("Finish without signature"), missing);
        }
    }

    cantDo() {
        this.close("cant_do", _t("Can't do"), _t("Fill in why."));
    }

    // What the server did not take

    useMine(entry) {
        const { read, version } = entry.theirs;
        this.work.again(entry, read === undefined ? { version } : { read });
    }

    async discard(entries, sure = true) {
        const title = _t("Discard");
        const text = entries.map((entry) => this.label(entry)).join("\n");
        if (!sure || (await this.work.ask({ title, text, ok: title })) !== null) {
            await this.work.drop(entries.map(({ key }) => key));
            if (!this.order) {
                this.props.back();
            }
        }
    }

    async copy(entry) {
        const text = [this.order.name, this.label(entry), this.words(entry)].join("\n");
        try {
            await navigator.clipboard.writeText(text);
            this.work.say(_t("Copied"), "success");
        } catch {
            this.work.say(text);
        }
    }

    /** The photo or the signature as a file: on the phone it is nowhere else. */
    async download(entry) {
        const data = await readFile(entry.key);
        if (data) {
            const link = document.createElement("a");
            link.href = imageUrl(data);
            link.download = `${this.order.name}-${entry.file}`.replace(/[^\w-]+/g, "-");
            link.click();
        }
    }
}
