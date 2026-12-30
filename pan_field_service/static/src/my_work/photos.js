import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { X2ManyField, x2ManyField } from "@web/views/fields/x2many/x2many_field";

// The camera opens over the browser, and a phone short of memory then closes
// the page: Odoo does not save the order while the dialog of a photo is open.
export class PhotosField extends X2ManyField {
    async onAdd(params) {
        try {
            if (!(await this.props.record.save())) {
                return;
            }
        } catch (error) {
            // Without a connection what was typed waits on the screen.
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
        }
        return super.onAdd(params);
    }
}

registry.category("fields").add("pan_photos", { ...x2ManyField, component: PhotosField });
