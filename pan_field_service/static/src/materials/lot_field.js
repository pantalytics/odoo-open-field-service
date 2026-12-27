import { useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { CharField, charField } from "@web/views/fields/char/char_field";

/** Typed, scanned, or picked from what is in the technician's stock. */
export class LotField extends CharField {
    static template = "pan_field_service.LotField";

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.lots = useState({ names: [] });
    }

    get listId() {
        return `lots-${this.props.record.id}`;
    }

    /** A scanner ends with Enter: on to the next line that needs a number, and
     * not to the product of that line. */
    onKeydown(ev) {
        const row = ev.target.closest(".o_data_row");
        if (ev.key !== "Enter" || !row) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const next = row.nextElementSibling;
        ev.target.blur();
        if (next?.matches(".o_data_row")) {
            next.querySelector("td[name=lot_name]")?.click();
        }
    }

    async onFocus() {
        const { data, evalContext } = this.props.record;
        const order = evalContext.parent?.id;
        if (order && data.product_id) {
            const args = [order, data.product_id.id];
            // Without a connection they type it.
            this.lots.names = await this.orm.silent.call("pan.fsm.material", "pan_lots", args).catch(() => []);
        }
    }
}

registry.category("fields").add("pan_lot", { ...charField, component: LotField });
