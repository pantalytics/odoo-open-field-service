import { loadJS } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { rpc, RPCError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { NameAndSignature } from "@web/core/signature/name_and_signature";
import { SignatureDialog } from "@web/core/signature/signature_dialog";
import { signatureField, SignatureField } from "@web/views/fields/signature/signature_field";

let fonts;

/** What the pad needs, once: read while there is a connection, for when there is none. */
export async function loadPad() {
    fonts ||= await rpc("/web/sign/get_fonts/", {}, { silent: true });
    await loadJS("/web/static/lib/signature_pad/signature_pad.umd.js");
}

class Pad extends NameAndSignature {
    /** Odoo asks for the fonts each time it opens: they are here. */
    setup() {
        super.setup();
        this.fonts = fonts;
        this.__owl__.willStart = [];
    }
}

class PadDialog extends SignatureDialog {
    static components = { ...SignatureDialog.components, NameAndSignature: Pad };
}

/** Odoo's signature, that also opens without a connection. */
export class WorkOrderSignature extends SignatureField {
    setup() {
        super.setup();
        const { dialogService } = this;
        this.dialogService = { add: (_dialog, props) => dialogService.add(PadDialog, props) };
    }

    async onClickSignature() {
        if (this.props.readonly || this.isOpening) {
            return;
        }
        this.isOpening = true;
        try {
            await loadPad();
        } catch (error) {
            if (error instanceof RPCError) {
                throw error;
            }
            const message = _t("No connection. Try again later.");
            this.notification.add(message, { type: "warning" });
            return;
        } finally {
            this.isOpening = false;
        }
        super.onClickSignature();
    }
}

registry.category("fields").add("pan_signature", {
    ...signatureField,
    component: WorkOrderSignature,
});
