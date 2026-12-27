import { useExternalListener } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { X2ManyField, x2ManyField } from "@web/views/fields/x2many/x2many_field";
import { ListRenderer } from "@web/views/list/list_renderer";

/** Odoo gives the line that was changed the focus back once it is saved. By then the
 *  technician is typing somewhere else, and that text is lost. */
class MaterialsList extends ListRenderer {
    setup() {
        super.setup();
        this.wasTapped = false;
        // Where they went last: a tap on a link takes no focus on an iPhone.
        useExternalListener(
            window,
            "pointerdown",
            ({ target }) => {
                this.wasTapped = Boolean(this.rootRef.el?.contains(target));
            },
            { capture: true }
        );
    }

    focus(el) {
        const now = document.activeElement;
        const isTyping = now?.isContentEditable || ["INPUT", "TEXTAREA"].includes(now?.tagName);
        if (!isTyping || this.wasTapped || this.tableRef.el?.contains(now)) {
            super.focus(el);
        }
        this.wasTapped = false;
    }
}

export class MaterialsField extends X2ManyField {
    static components = { ...X2ManyField.components, ListRenderer: MaterialsList };
}

registry.category("fields").add("pan_materials", { ...x2ManyField, component: MaterialsField });
