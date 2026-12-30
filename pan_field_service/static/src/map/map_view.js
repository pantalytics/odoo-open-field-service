import { registry } from "@web/core/registry";
import { visitXML } from "@web/core/utils/xml";
import { MapController } from "./map_controller";
import { MapModel } from "./map_model";
import { MapRenderer } from "./map_renderer";

export class MapArchParser {
    parse(arch, fields) {
        const shown = [];
        visitXML(arch, (node) => {
            const name = node.getAttribute("name");
            if (node.tagName === "field" && name in fields && node.getAttribute("invisible") !== "1") {
                shown.push({ name, string: node.getAttribute("string") || fields[name].string });
            }
        });
        return { shown, route: arch.getAttribute("route") || "person" };
    }
}

export const mapView = {
    type: "pan_map",
    ArchParser: MapArchParser,
    Controller: MapController,
    Model: MapModel,
    Renderer: MapRenderer,
    searchMenuTypes: ["filter", "groupBy", "favorite"],

    props(genericProps, view) {
        const { arch, relatedModels, resModel } = genericProps;
        return {
            ...genericProps,
            archInfo: new view.ArchParser().parse(arch, relatedModels[resModel].fields),
            Model: view.Model,
            Renderer: view.Renderer,
        };
    },
};

registry.category("views").add("pan_map", mapView);
