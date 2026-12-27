import { Component, onWillUnmount, useRef } from "@odoo/owl";
import { useBus } from "@web/core/utils/hooks";
import { useModel } from "@web/model/model";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";

export class MapController extends Component {
    static template = "pan_field_service.MapController";
    static components = { CogMenu, Layout, SearchBar };
    static props = { ...standardViewProps, archInfo: Object, Model: Function, Renderer: Function };

    setup() {
        const { archInfo, resModel, fields } = this.props;
        this.model = useModel(this.props.Model, { archInfo, resModel, fields });
        useBus(this.model.bus, "update", () => this.render(true));
        useSetupAction({ rootRef: useRef("root") });
        this.searchBarToggler = useSearchBarToggler();
        onWillUnmount(() => this.model.destroy());
    }

    get rendererProps() {
        return {
            model: this.model,
            version: this.model.version,
            archInfo: this.props.archInfo,
            noContentHelp: this.props.info.noContentHelp || "",
            open: this.open.bind(this),
        };
    }

    open(record) {
        const activeIds = this.model.data.records.map(({ id }) => id);
        return this.props.selectRecord(record.id, { activeIds });
    }
}
