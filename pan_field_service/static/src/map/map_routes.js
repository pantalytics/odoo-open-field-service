import { deserializeDate, deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

// White numbers are readable on each of these.
export const COLORS = [
    "#1f6fb2", "#b8433a", "#2e7d4f", "#7b4fa3", "#a35a00", "#00757f",
    "#a83a78", "#5d6b1e", "#4a4fb5", "#8a5a44", "#00695c", "#6d4c8f",
];
export const GREY = "#6c757d";
const MAPS = "https://www.google.com/maps/dir/?api=1&travelmode=driving";

/** The day an order is on. One of several days is on the route of today while it lasts. */
function dayOf(record) {
    if (!record.scheduled_date_start) {
        return null;
    }
    const today = DateTime.local().startOf("day");
    const start = deserializeDateTime(record.scheduled_date_start).startOf("day");
    const end = record.scheduled_date_end && deserializeDateTime(record.scheduled_date_end);
    return start < today && end && end > today ? today : start;
}

/** What a search bar group is called for a record: [[key, title, order]], several for a many2many. */
function valuesOf(record, groupBy, fields) {
    const [name, interval = "month"] = groupBy.split(":");
    const { type, selection } = fields[name];
    const value = record[name];
    if (["date", "datetime"].includes(type) && value) {
        const at = (type === "date" ? deserializeDate : deserializeDateTime)(value).startOf(interval);
        const formats = { year: "y", month: "LLLL y", week: "'W'W kkkk", quarter: "'Q'q y" };
        return [[at.toISODate(), at.toFormat(formats[interval] || "DDD"), at.toISODate()]];
    }
    if (type === "many2one" && value) {
        return [[value[0], value[1], value[1]]];
    }
    if (type === "selection" && value) {
        const index = selection.findIndex(([key]) => key === value);
        return [[value, selection[index]?.[1] || value, index]];
    }
    if (type === "boolean") {
        return [[value, value ? _t("Yes") : _t("No"), value ? 0 : 1]];
    }
    if (type === "many2many" || type === "one2many") {
        const names = Object.fromEntries(name === "person_ids" ? record.pan_workers : []);
        const found = value.map((id) => [id, names[id] || `${fields[name].string} ${id}`, names[id] || id]);
        return found.length ? found : [[false, _t("None"), ""]];
    }
    return [[value, value || value === 0 ? String(value) : _t("None"), value || ""]];
}

/**
 * The parts of the list: a route per worker and day, a route per day for who sees only their own work, or the
 * groups of the search bar. A stop has a number when it has a time and was not cancelled.
 */
export function makeSections(records, { route, groupBy, fields }) {
    const sections = new Map();
    const own = groupBy.length && groupBy[0] !== "person_id";
    const add = (key, values, record) => {
        if (!sections.has(key)) {
            sections.set(key, { key, stops: [], ...values() });
        }
        sections.get(key).stops.push({ id: `${key}/${record.id}`, record });
    };
    for (const record of records) {
        if (own) {
            for (const [key, title, order] of valuesOf(record, groupBy[0], fields)) {
                add(`${key}`, () => ({ title, day: null, color: key || title, order: [order], isRoute: false }), record);
            }
            continue;
        }
        const day = dayOf(record);
        const workers = route === "day" ? [[0, ""]] : record.pan_workers;
        for (const [id, name] of workers.length ? workers : [[false, _t("Unassigned")]]) {
            add(
                `${id}/${day ? day.toISODate() : ""}`,
                () => ({
                    title: name,
                    day,
                    color: id,
                    order: [day ? day.toISODate() : "9999", id === false ? 1 : 0, name],
                    isRoute: Boolean(day) && id !== false,
                }),
                record
            );
        }
    }
    const compare = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : `${a}`.localeCompare(`${b}`));
    const list = [...sections.values()].sort(
        (a, b) => a.order.map((value, i) => compare(value, b.order[i])).find((c) => c) || 0
    );
    // The same worker has the same colour on every day, by name so that a filter changes little.
    const keys = [...new Map(list.map((s) => [s.color, s.title]))].sort((a, b) => `${a[1]}`.localeCompare(`${b[1]}`));
    const colors = new Map(keys.filter(([key]) => key !== false).map(([key], i) => [key, COLORS[i % COLORS.length]]));
    for (const section of list) {
        section.color = colors.get(section.color) || GREY;
        let number = 0;
        for (const stop of section.stops) {
            stop.color = section.color;
            const { scheduled_date_start: start, pan_is_cancelled: isCancelled } = stop.record;
            stop.number = (section.isRoute || own) && start && !isCancelled ? ++number : null;
        }
    }
    return list;
}

export function hasPlace({ pan_place: { lat, lng } }) {
    return Boolean(lat || lng);
}

/** From where the phone is to this address. */
export function navigateUrl({ pan_place: { to } }) {
    return to && `${MAPS}&destination=${encodeURIComponent(to)}`;
}

/**
 * The route in Google Maps, from where the phone is. Google takes three stops on the way in the browser of a phone
 * and nine elsewhere, and an address of 2048 characters: a longer day is several links, each from the last stop of
 * the one before.
 */
export function routeLinks(stops, isPhone) {
    const most = isPhone ? 4 : 10;
    let left = stops.filter(({ record }) => record.pan_place.to && !record.pan_is_cancelled);
    const open = left.filter(({ record }) => !record.is_closed);
    left = (open.length ? open : left).filter(
        ({ record }, i, all) => !i || all[i - 1].record.pan_place.to !== record.pan_place.to
    );
    const to = (stop) => encodeURIComponent(stop.record.pan_place.to);
    const links = [];
    let last = null;
    while (left.length) {
        let size = Math.min(most, left.length);
        let url;
        do {
            const part = left.slice(0, size);
            url = `${MAPS}${last ? `&origin=${to(last)}` : ""}&destination=${to(part.at(-1))}`;
            if (size > 1) {
                url += `&waypoints=${part.slice(0, -1).map(to).join("%7C")}`;
            }
        } while (url.length > 2048 && --size);
        const part = left.splice(0, size || 1);
        last = part.at(-1);
        links.push({ url, from: part[0].number, to: last.number });
    }
    return links;
}
