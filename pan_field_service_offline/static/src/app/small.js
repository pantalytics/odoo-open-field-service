import { Component, onMounted, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { showHours } from "./format";

/** A field to type in, that nobody else writes in while somebody is typing. */
export class TextBox extends Component {
    static template = "pan_field_service_offline.TextBox";
    static props = {
        value: String,
        onInput: Function,
        id: { type: String, optional: true },
        rows: { type: Number, optional: true },
        type: { type: String, optional: true },
        inputmode: { type: String, optional: true },
        placeholder: { type: String, optional: true },
        isWrong: { type: Boolean, optional: true },
    };

    setup() {
        this.input = useRef("input");
        useEffect(
            (value) => {
                const { el } = this.input;
                if (el !== document.activeElement && el.value !== value) {
                    el.value = value;
                }
            },
            () => [this.props.value]
        );
    }

    onBlur() {
        if (!this.props.isWrong && this.input.el.value !== this.props.value) {
            // What was typed last may still be on its way.
            setTimeout(() => {
                const { el } = this.input;
                if (el && !this.props.isWrong && el !== document.activeElement) {
                    el.value = this.props.value;
                }
            }, 1000);
        }
    }
}

/** One question of the app, instead of a dialog of the browser: that one can be off. */
export class Ask extends Component {
    static template = "pan_field_service_offline.Ask";
    static props = { ask: Object };

    setup() {
        this.state = useState({ value: "", isMissing: false });
        this.input = useRef("input");
        onMounted(() => this.input.el?.focus());
    }

    ok() {
        const { input } = this.props.ask;
        const value = this.state.value.trim();
        if (input && !value) {
            this.state.isMissing = true;
            return;
        }
        if (input === "moment") {
            const moment = new Date(value).getTime();
            const { after } = this.props.ask;
            if (!(moment > after && moment <= Date.now())) {
                this.state.isMissing = true;
                return;
            }
            return this.props.ask.answer(moment);
        }
        this.props.ask.answer(value);
    }
}

/** Where somebody signs, over the whole screen. */
export class Pad extends Component {
    static template = "pan_field_service_offline.Pad";
    static components = { TextBox };
    static props = {
        name: String,
        close: Function,
        save: Function,
        hours: { type: Number, optional: true },
    };

    setup() {
        this.showHours = showHours;
        this.canvas = useRef("canvas");
        this.state = useState({ name: this.props.name, missing: "" });
        const resize = () => this.resize();
        onMounted(() => {
            this.pad = new window.SignaturePad(this.canvas.el, {
                penColor: "black",
                backgroundColor: "rgba(255,255,255,0)",
                minWidth: 1.5,
                maxWidth: 3,
            });
            this.resize();
            window.addEventListener("resize", resize);
        });
        onWillUnmount(() => {
            window.removeEventListener("resize", resize);
            this.pad.off();
        });
    }

    /** Turned the phone: what was drawn stays. */
    resize() {
        const { el } = this.canvas;
        const lines = this.pad.toData();
        const ratio = Math.max(window.devicePixelRatio || 1, 1);
        el.width = el.offsetWidth * ratio;
        el.height = el.offsetHeight * ratio;
        el.getContext("2d").scale(ratio, ratio);
        this.pad.clear();
        this.pad.fromData(lines);
    }

    clear() {
        this.pad.clear();
    }

    save() {
        const name = this.state.name.trim();
        this.state.missing = !name ? "name" : this.pad.isEmpty() ? "signature" : "";
        if (!this.state.missing) {
            this.props.save({ name, picture: this.picture });
        }
    }

    /** Only where something is drawn: a phone upright is mostly empty. */
    get picture() {
        const margin = 12;
        const points = this.pad.toData().flatMap((line) => line.points);
        const all = (name) => points.map((point) => point[name]);
        const left = Math.max(0, Math.min(...all("x")) - margin);
        const top = Math.max(0, Math.min(...all("y")) - margin);
        const { el } = this.canvas;
        const ratio = el.width / el.offsetWidth;
        const width = Math.min(el.offsetWidth, Math.max(...all("x")) + margin) - left;
        const height = Math.min(el.offsetHeight, Math.max(...all("y")) + margin) - top;
        const cut = document.createElement("canvas");
        cut.width = Math.max(1, Math.round(width * ratio));
        cut.height = Math.max(1, Math.round(height * ratio));
        cut.getContext("2d").drawImage(el, -left * ratio, -top * ratio);
        return cut.toDataURL("image/png").split(",")[1];
    }
}
