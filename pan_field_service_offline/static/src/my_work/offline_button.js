import { onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { MyWorkRenderer } from "@pan_field_service/my_work/my_work";
import { onOthers, sync } from "../shared/sender";
import { countEntries, currentOwner } from "../shared/store";

const PAUSE = 60 * 1000;
let last = 0;

/** Take the work along while there is a connection, without anybody asking for it. */
async function takeAlong() {
    if (Date.now() - last < PAUSE) {
        return;
    }
    last = Date.now();
    try {
        await navigator.serviceWorker?.register("/field-service/sw.js", { scope: "/field-service/" });
        await sync(currentOwner());
    } catch {
        // No https, or no room: the page itself says so.
    }
}

patch(MyWorkRenderer.prototype, {
    setup() {
        super.setup();
        this.offline = useState({ waiting: 0 });
        let isHere = true;
        const count = async () => {
            const owner = currentOwner();
            const waiting = owner ? await countEntries(owner).catch(() => 0) : 0;
            if (isHere) {
                this.offline.waiting = waiting;
            }
        };
        const stop = onOthers(count);
        onWillStart(() => {
            count();
            takeAlong().then(count);
        });
        onWillUnmount(() => {
            isHere = false;
            stop();
        });
    },
});
