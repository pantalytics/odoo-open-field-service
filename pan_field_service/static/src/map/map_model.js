import { browser } from "@web/core/browser/browser";
import { KeepLast } from "@web/core/utils/concurrency";
import { Model } from "@web/model/model";
import { makeSections } from "./map_routes";

const FIELDS = [
    "display_name", "scheduled_date_start", "scheduled_date_end", "pan_customer_id", "pan_address", "is_closed",
    "pan_is_cancelled",
];
const ASK_AGAIN = 5000;
const MAX_TIMES = 120;

export class MapModel extends Model {
    setup(params) {
        this.meta = params;
        this.keepLast = new KeepLast();
        this.data = { records: [], count: 0, tiles: false, look_up: false };
        this.sections = [];
        // Goes up with every other search: the map then shows all of it.
        this.version = 0;
    }

    async load({ domain, groupBy, context } = {}) {
        const params = { ...this.params, ...(domain && { domain, groupBy, context }) };
        this.params = params;
        const { fields, archInfo, resModel } = this.meta;
        const [name] = (params.groupBy[0] || "").split(":");
        const names = [...FIELDS, ...archInfo.shown.map((field) => field.name), name].filter((n) => n in fields);
        const data = await this.keepLast.add(
            this.orm.call(resModel, "pan_map_load", [params.domain, [...new Set(names)]], { context: params.context })
        );
        this.data = data;
        this.version++;
        this.group();
        this.notify();
        this.lookUp();
    }

    group() {
        this.sections = makeSections(this.data.records, {
            route: this.meta.archInfo.route,
            groupBy: this.params.groupBy.filter((name) => name.split(":")[0] in this.meta.fields),
            fields: this.meta.fields,
        });
    }

    withState(...states) {
        return this.data.records.filter(({ pan_place }) => states.includes(pan_place.state)).map(({ id }) => id);
    }

    /** Has the server look up what it never did, and asks now and then how far it is. */
    async lookUp() {
        this.stop();
        const { version } = this;
        const news = this.data.look_up ? this.withState("new") : [];
        if (news.length) {
            await this.ask("pan_map_look_up", news, version);
        }
        const again = async (times) => {
            const wanted = this.withState("wanted");
            if (version !== this.version || this.isStopped || !wanted.length || !times) {
                return;
            }
            this.timer = browser.setTimeout(async () => {
                if (!document.hidden) {
                    await this.ask("pan_map_places", wanted, version);
                }
                again(times - 1);
            }, ASK_AGAIN);
        };
        again(MAX_TIMES);
    }

    async ask(method, ids, version) {
        try {
            const places = await this.orm.silent.call(this.meta.resModel, method, [ids]);
            if (version === this.version && !this.isStopped) {
                this.setPlaces(places);
            }
        } catch {
            // No connection: the list and the pins that are there stay.
        }
    }

    setPlaces(places) {
        let isChanged = false;
        for (const record of this.data.records) {
            const place = places[record.id];
            if (place && JSON.stringify(place) !== JSON.stringify(record.pan_place)) {
                record.pan_place = place;
                isChanged = true;
            }
        }
        if (isChanged) {
            this.notify();
        }
    }

    /** Every order at that location goes along. */
    async move(record, lat, lng) {
        const { location } = record.pan_place;
        const { resModel } = this.meta;
        await this.orm.call(resModel, "pan_map_move", [[record.id], location, lat, lng]);
        const there = this.data.records.filter(({ pan_place }) => pan_place.location === location);
        this.setPlaces(await this.orm.call(resModel, "pan_map_places", [there.map(({ id }) => id)]));
    }

    stop() {
        browser.clearTimeout(this.timer);
    }

    destroy() {
        this.isStopped = true;
        this.stop();
    }
}
