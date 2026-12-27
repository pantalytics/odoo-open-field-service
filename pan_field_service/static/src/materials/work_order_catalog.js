// Account gives the catalog its search model, so that has to come first.
import "@account/components/product_catalog/kanban_view";
import "@account/components/product_catalog/kanban_record";
import "@account/components/product_catalog/kanban_model";
import { onWillUnmount, useSubEnv } from "@odoo/owl";
import { ProductCatalogKanbanController } from "@product/product_catalog/kanban_controller";
import { ProductCatalogKanbanRecord } from "@product/product_catalog/kanban_record";
import { ProductCatalogKanbanRenderer } from "@product/product_catalog/kanban_renderer";
import { productCatalogKanbanView } from "@product/product_catalog/kanban_view";
import { ProductCatalogOrderLine } from "@product/product_catalog/order_line/order_line";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";

export class WorkOrderCatalogLine extends ProductCatalogOrderLine {
    static template = "pan_field_service.WorkOrderCatalogLine";
    static props = { ...ProductCatalogOrderLine.props, onHand: { type: Number, optional: true } };

    get showPrice() {
        return this.env.showPrice;
    }
}

/** What the card shows is on the order, or on its way there. */
export class WorkOrderCatalogRecord extends ProductCatalogKanbanRecord {
    setup() {
        super.setup();
        this.notification = useService("notification");
        useSubEnv({ showPrice: this.props.record.context.pan_show_price });
        this.saved = this.productCatalogData.quantity;
        // How many the order can have now: a press whose answer got lost counts too.
        this.known = new Set([this.saved]);
        const save = () => {
            this.debouncedUpdateQuantity.cancel(true);
            return this._pendingUpdate;
        };
        const { waiting } = this.props.record.model;
        waiting.add(save);
        onWillUnmount(() => waiting.delete(save));
    }

    get orderLineComponent() {
        return WorkOrderCatalogLine;
    }

    _getUpdateQuantityAndGetPriceParams() {
        const params = super._getUpdateQuantityAndGetPriceParams();
        params.pan_known = [...this.known];
        this.known.add(params.quantity);
        this.sent = params.quantity;
        return params;
    }

    async _updateQuantity() {
        const data = this.productCatalogData;
        let now;
        try {
            now = await this._updateQuantityAndGetPrice();
        } catch (error) {
            data.quantity = this.saved;
            if (error instanceof ConnectionLostError) {
                this.notification.add(_t("No connection. Not saved."), { type: "warning" });
                return;
            }
            throw error;
        }
        this.saved = now.quantity;
        this.known = new Set([now.quantity]);
        data.price = now.price;
        if (now.changed || data.quantity === this.sent) {
            data.quantity = now.quantity;
        }
        if (now.changed) {
            this.notification.add(_t("Somebody changed this meanwhile. Look at the number again."), {
                type: "warning",
            });
        }
    }
}

export class WorkOrderCatalogRenderer extends ProductCatalogKanbanRenderer {
    static template = "pan_field_service.WorkOrderCatalogRenderer";
    static components = { ...ProductCatalogKanbanRenderer.components, KanbanRecord: WorkOrderCatalogRecord };
}

export class WorkOrderCatalogController extends ProductCatalogKanbanController {
    setup() {
        super.setup();
        // The order shows what was pressed last.
        useSetupAction({
            beforeLeave: () => Promise.allSettled([...this.model.waiting].map((save) => save())),
        });
    }

    async setOrderStateInfo() {
        this.orderStateInfo = {};
    }

    _defineButtonContent() {
        this.buttonString = _t("Back to work order");
    }

    /** After a reload there is nothing to go back to: everybody has their own form. */
    async backToQuotation() {
        if (this.env.config.breadcrumbs.length > 1) {
            return super.backToQuotation();
        }
        const action = await this.orm.call(this.orderResModel, "get_formview_action", [[this.orderId]]);
        return this.actionService.doAction(action);
    }
}

export class WorkOrderCatalogModel extends productCatalogKanbanView.Model {
    setup() {
        super.setup(...arguments);
        this.waiting = new Set();
    }
}

registry.category("views").add("pan_work_order_catalog", {
    ...productCatalogKanbanView,
    Controller: WorkOrderCatalogController,
    Model: WorkOrderCatalogModel,
    Renderer: WorkOrderCatalogRenderer,
});
