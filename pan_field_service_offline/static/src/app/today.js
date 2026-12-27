import { App, Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { getTemplate } from "@web/core/templates";
import { dayOf, showDay, showMoment, showTime } from "./format";
import { OrderScreen } from "./order_screen";
import { Ask } from "./small";
import { _t, translate } from "./text";
import { Work } from "./work";

const DAY = 24 * 3600 * 1000;

export class Today extends Component {
    static template = "pan_field_service_offline.Today";
    static components = { Ask, OrderScreen };
    static props = { work: Object };

    setup() {
        this.work = this.props.work;
        this.data = useState(this.work.data);
        this.state = useState({ id: this.fromAddress() });
        Object.assign(this, { showMoment, showTime });
        const onAddress = () => {
            this.state.id = this.fromAddress();
            window.scrollTo(0, 0);
        };
        onMounted(() => window.addEventListener("hashchange", onAddress));
        onWillUnmount(() => window.removeEventListener("hashchange", onAddress));
        this.back = () => (window.location.hash = "");
    }

    /** So that the back button of the phone goes back to the list. */
    fromAddress() {
        return Number(window.location.hash.slice(1)) || null;
    }

    get current() {
        return this.data.orders.find(({ id }) => id === this.state.id);
    }

    get waiting() {
        const { length } = this.data.entries.filter((entry) => !entry.refused);
        return !length ? "" : length === 1 ? _t("1 change waits") : _t("%s changes wait", length);
    }

    get refused() {
        return this.data.entries.filter((entry) => entry.refused);
    }

    toTop() {
        window.scrollTo(0, 0);
    }

    /** Like My work today, with the days after it. */
    get groups() {
        const today = dayOf(Date.now());
        const groups = new Map();
        const put = (order, key, title) => {
            if (!groups.has(key)) {
                groups.set(key, { key, title, orders: [] });
            }
            groups.get(key).orders.push(order);
        };
        const byTime = (a, b) => (a.planned || "").localeCompare(b.planned || "") || a.id - b.id;
        for (const order of [...this.data.orders].sort(byTime)) {
            const day = order.planned && dayOf(order.planned);
            if (order.closed || order.isGone) {
                put(order, Infinity, _t("To send"));
            } else if (!day) {
                put(order, today + 1000 * DAY, _t("Not planned"));
            } else if (day <= today) {
                put(order, today, _t("Today"));
            } else {
                put(order, day, showDay(day));
            }
        }
        return [...groups.values()].sort((a, b) => a.key - b.key);
    }

    isOtherDay(order) {
        return order.planned && dayOf(order.planned) < dayOf(Date.now());
    }

    has(order, isRefused) {
        const entries = this.data.entries.filter((entry) => entry.order === order.id);
        return isRefused ? entries.some((entry) => entry.refused) : entries.length > 0;
    }
}

function whenLoaded() {
    return document.readyState === "loading"
        ? new Promise((resolve) => document.addEventListener("DOMContentLoaded", resolve))
        : Promise.resolve();
}

async function start() {
    await whenLoaded();
    const target = document.getElementById("o_pan_today");
    if (!target) {
        return;
    }
    const work = new Work();
    let app;
    // The words are part of the templates: with other words it is made again.
    const show = () => {
        app?.destroy();
        document.title = _t("My work today");
        app = new App(Today, {
            getTemplate,
            props: { work },
            translateFn: translate,
            translatableAttributes: ["placeholder", "title", "aria-label", "alt"],
        });
        return app.mount(target);
    };
    await work.start(show);
}

start();
