import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { hasPlace, navigateUrl, routeLinks } from "./map_routes";

/* global L */

const LIB = "/pan_field_service/static/lib/leaflet";
const { DateTime } = luxon;
const PROBLEMS = {
    new: _t("Not on the map yet"),
    wanted: _t("Not on the map yet"),
    not_found: _t("Address not found"),
    incomplete: _t("No complete address"),
};
// What the map showed, for who comes back from an order, also with the back button of the phone.
const last = { orders: null, folded: [], selected: null, view: null };
const IN_A_ROW = 5; // pins of one place next to each other

export class MapRenderer extends Component {
    static template = "pan_field_service.MapRenderer";
    static props = {
        model: Object,
        version: Number,
        archInfo: Object,
        noContentHelp: { optional: true },
        open: Function,
    };

    setup() {
        this.notification = useService("notification");
        this.ui = useService("ui");
        this.mapRef = useRef("map");
        this.rootRef = useRef("root");
        this.navigateUrl = navigateUrl;
        const shown = last.orders === this.orders ? last : {};
        this.state = useState({
            selected: shown.selected || null,
            folded: new Set(shown.folded),
            moving: null,
            saving: false,
            hasTiles: true,
            listHeight: null,
        });
        this.view = shown.view;
        this.markers = new Map();
        onWillStart(() => Promise.all([loadJS(`${LIB}/leaflet.js`), loadCSS(`${LIB}/leaflet.css`)]));
        onMounted(() => this.start());
        onWillUnmount(() => {
            this.remember();
            this.observer?.disconnect();
            this.map?.remove();
        });
        useEffect(
            () => this.draw(),
            () => [this.props.version, this.placesKey, [...this.state.folded].join()]
        );
        useEffect(
            () => this.showSelected(),
            () => [this.state.selected, this.props.version, this.placesKey, [...this.state.folded].join()]
        );
    }

    get orders() {
        return this.props.model.data.records.map(({ id }) => id).join();
    }

    get sections() {
        return this.props.model.sections;
    }

    get placesKey() {
        return this.props.model.data.records.map(({ pan_place: p }) => `${p.lat},${p.lng}`).join();
    }

    // ------------------------------------------------------------------------------------------------- map

    start() {
        this.map = L.map(this.mapRef.el, { zoomControl: false, worldCopyJump: true });
        L.control.zoom({ position: "topright", zoomInTitle: _t("Zoom in"), zoomOutTitle: _t("Zoom out") }).addTo(this.map);
        this.map.attributionControl.setPrefix(false);
        this.lines = L.layerGroup().addTo(this.map);
        this.pins = L.layerGroup().addTo(this.map);
        if (this.view) {
            this.map.setView(this.view.center, this.view.zoom);
            this.fitted = this.props.version;
        } else {
            this.map.setView([30, 5], 2);
        }
        this.addTiles();
        this.map.on("click", ({ latlng }) => this.mover?.setLatLng(latlng));
        // The first pins may come while somebody looks around already.
        this.map.on("dragstart", () => (this.isTouched = true));
        this.observer = new ResizeObserver(() => this.map.invalidateSize({ pan: false }));
        this.observer.observe(this.mapRef.el);
    }

    addTiles() {
        const { tiles } = this.props.model.data;
        if (!tiles) {
            return;
        }
        try {
            const layer = L.tileLayer(tiles.url, {
                attribution: tiles.credit,
                maxZoom: 19,
                // Openstreetmap.org wants to know which site asks; the page itself stays private.
                referrerPolicy: "strict-origin-when-cross-origin",
            });
            layer.on("tileerror", () => (this.state.hasTiles = false));
            layer.on("tileload", () => (this.state.hasTiles = true));
            layer.addTo(this.map);
        } catch {
            this.state.hasTiles = false; // an address of a server that Leaflet cannot read
        }
    }

    draw() {
        this.pins.clearLayers();
        this.lines.clearLayers();
        this.markers.clear();
        const here = new Map();
        const points = [];
        for (const section of this.sections) {
            if (this.state.folded.has(section.key)) {
                continue;
            }
            const placed = section.stops.filter(({ record }) => hasPlace(record));
            for (const stop of placed) {
                const { lat, lng } = stop.record.pan_place;
                const key = `${lat.toFixed(5)},${lng.toFixed(5)}`;
                const index = here.get(key) || 0;
                here.set(key, index + 1);
                points.push([lat, lng]);
                const marker = L.marker([lat, lng], {
                    icon: this.icon(stop, index),
                    title: this.pinTitle(stop, section),
                    alt: this.pinTitle(stop, section),
                    riseOnHover: true,
                });
                marker.on("click", () => this.select(stop, true));
                this.pins.addLayer(marker);
                this.markers.set(stop.id, marker);
            }
            if (section.isRoute && placed.length > 1) {
                const line = placed.map(({ record: { pan_place } }) => [pan_place.lat, pan_place.lng]);
                this.lines.addLayer(L.polyline(line, { color: section.color, weight: 3, opacity: 0.7, interactive: false }));
            }
        }
        const isNew = this.fitted !== this.props.version;
        if (points.length && (isNew || (!this.isTouched && !this.state.moving && points.length !== this.fittedPoints))) {
            this.fitted = this.props.version;
            this.fittedPoints = points.length;
            this.isTouched = isNew ? false : this.isTouched;
            this.map.fitBounds(points, { padding: [40, 40], maxZoom: 15, animate: false });
        }
    }

    /** An element with the text set as text: a name of a customer is never read as HTML. */
    icon(stop, index) {
        const pin = document.createElement("div");
        pin.className = "o_pan_map_pin";
        pin.style.backgroundColor = stop.color;
        const number = document.createElement("span");
        number.textContent = stop.number ?? "";
        pin.append(number);
        const x = 14 - (index % IN_A_ROW) * 30;
        const y = 34 + Math.floor(index / IN_A_ROW) * 30;
        const className = `o_pan_map_marker ${stop.record.is_closed ? "o_pan_map_done" : ""} ${stop.record.pan_is_cancelled ? "o_pan_map_cancelled" : ""}`;
        return L.divIcon({ html: pin, className, iconSize: [28, 28], iconAnchor: [x, y] });
    }

    pinTitle({ number, record }, section) {
        const parts = [number, section.title, this.time(record), record.display_name, this.customer(record)];
        return parts.filter(Boolean).join(" ");
    }

    zoomTo(section) {
        const points = section.stops.filter(({ record }) => hasPlace(record)).map(({ record: { pan_place: p } }) => [p.lat, p.lng]);
        if (points.length) {
            this.map.fitBounds(points, { padding: [40, 40], maxZoom: 15 });
        }
    }

    remember() {
        if (this.map && this.fitted !== undefined) {
            const { lat, lng } = this.map.getCenter();
            last.orders = this.orders;
            last.view = { center: [lat, lng], zoom: this.map.getZoom() };
            last.selected = this.state.selected;
            last.folded = [...this.state.folded];
        }
    }

    // ------------------------------------------------------------------------------------------------ list

    select(stop, fromMap = false) {
        if (this.state.moving) {
            return;
        }
        this.fromMap = fromMap;
        this.state.selected = this.state.selected === stop.id && !fromMap ? null : stop.id;
    }

    showSelected() {
        const { selected } = this.state;
        for (const [id, marker] of this.markers) {
            marker.getElement()?.classList.toggle("o_pan_map_selected", id === selected);
            marker.setZIndexOffset(id === selected ? 10000 : 0);
        }
        const marker = this.markers.get(selected);
        const row = this.rootRef.el.querySelector(".o_pan_map_stop.o_pan_map_open");
        if (this.fromMap) {
            row?.scrollIntoView({ block: "nearest" });
        } else if (marker && !this.map.getBounds().pad(-0.1).contains(marker.getLatLng())) {
            this.map.panTo(marker.getLatLng());
        }
    }

    fold(section) {
        const { folded } = this.state;
        folded.has(section.key) ? folded.delete(section.key) : folded.add(section.key);
    }

    /** On a phone: drag the bar for more list or more map, or tap it. */
    pull(ev) {
        const bar = ev.currentTarget;
        const height = this.rootRef.el.clientHeight;
        const at = (y) => Math.min(Math.max(1 - (y - this.rootRef.el.getBoundingClientRect().top) / height, 0.12), 0.88);
        const startY = ev.clientY;
        let isDragged = false;
        bar.setPointerCapture(ev.pointerId);
        const move = (e) => {
            isDragged ||= Math.abs(e.clientY - startY) > 5;
            if (isDragged) {
                this.state.listHeight = at(e.clientY);
            }
        };
        const stop = () => {
            bar.removeEventListener("pointermove", move);
            bar.removeEventListener("pointerup", stop);
            bar.removeEventListener("pointercancel", stop);
            this.isPulled = isDragged;
        };
        bar.addEventListener("pointermove", move);
        bar.addEventListener("pointerup", stop);
        bar.addEventListener("pointercancel", stop);
    }

    tapBar() {
        if (!this.isPulled) {
            this.state.listHeight = (this.state.listHeight || 0.5) > 0.6 ? 0.5 : 0.88;
        }
        this.isPulled = false;
    }

    get listStyle() {
        const { listHeight } = this.state;
        return listHeight ? `--o-pan-map-list: ${(listHeight * 100).toFixed(1)}%` : "";
    }

    title(section) {
        const day = section.day && section.day.toLocaleString({ weekday: "short", day: "numeric", month: "short" });
        if (section.title) {
            return [section.title, day].filter(Boolean).join(", ");
        }
        return day || _t("Not planned");
    }

    links(section) {
        return section.isRoute ? routeLinks(section.stops, isMobileOS() || this.ui.isSmall) : [];
    }

    time(record) {
        if (!record.scheduled_date_start) {
            return "";
        }
        const start = deserializeDateTime(record.scheduled_date_start);
        const isToday = start.hasSame(DateTime.local(), "day");
        const isInDay = this.sections.some((s) => s.day);
        return isToday || isInDay ? start.toLocaleString(DateTime.TIME_SIMPLE) : formatDateTime(start, { showSeconds: false });
    }

    customer(record) {
        return record.pan_customer_id ? record.pan_customer_id[1] : "";
    }

    problem(record) {
        return hasPlace(record) ? "" : PROBLEMS[record.pan_place.state];
    }

    /** The fields of the view that say something, as [{name, string, text}]. */
    details(record) {
        const { fields } = this.props.model.meta;
        return this.props.archInfo.shown
            .map(({ name, string }) => {
                const { type } = fields[name];
                const value = record[name];
                if (value === false && type !== "boolean") {
                    return { name, string, text: "" };
                }
                if (type === "many2one") {
                    return { name, string, text: value[1] };
                }
                const format = registry.category("formatters").get(type, String);
                const isMoment = type === "datetime" && deserializeDateTime(value);
                return { name, string, text: `${format(isMoment || value, { field: fields[name] })}` };
            })
            .filter(({ text }) => text);
    }

    // ------------------------------------------------------------------------------------------ move a pin

    startMove(stop) {
        const { record } = stop;
        const { lat, lng } = record.pan_place;
        const at = hasPlace(record) ? [lat, lng] : this.map.getCenter();
        const icon = this.icon({ ...stop, number: "", color: "#212529" }, 0);
        this.mover = L.marker(at, { icon, draggable: true, autoPan: true, zIndexOffset: 20000 }).addTo(this.map);
        this.mover.getElement().classList.add("o_pan_map_mover");
        this.markers.get(stop.id)?.setOpacity(0.3);
        this.state.moving = stop;
        this.map.panTo(at);
    }

    stopMove() {
        this.mover?.remove();
        this.mover = null;
        this.markers.get(this.state.moving?.id)?.setOpacity(1);
        this.state.moving = null;
    }

    async saveMove() {
        const { lat, lng } = this.mover.getLatLng().wrap();
        this.state.saving = true;
        try {
            await this.props.model.move(this.state.moving.record, lat, lng);
            this.notification.add(_t("Pin saved"), { type: "success" });
            this.stopMove();
        } finally {
            this.state.saving = false;
        }
    }
}
