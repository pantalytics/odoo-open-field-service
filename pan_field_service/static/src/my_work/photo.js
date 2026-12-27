import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ImageField, imageField } from "@web/views/fields/image/image_field";

const LARGEST = 1920; // as large as the server keeps it

/** A photo of a phone is five times as large as what is kept of it. Always a JPEG: the
 *  report does not draw a WebP. Fails on what is no picture. */
export async function photoOf({ data, type }) {
    const image = new Image();
    image.src = `data:${type};base64,${data}`;
    await image.decode();
    const ratio = Math.min(1, LARGEST / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * ratio);
    canvas.height = Math.round(image.height * ratio);
    const context = canvas.getContext("2d");
    context.fillStyle = "white"; // under what is transparent
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const photo = canvas.toDataURL("image/jpeg", ratio < 1 ? 0.85 : 0.92).split(",")[1];
    if (!photo) {
        throw new Error("Nothing drawn");
    }
    return photo;
}

export class PhotoField extends ImageField {
    async onFileUploaded(file) {
        let data;
        try {
            data = await photoOf(file);
        } catch {
            this.notification.add(_t("This photo cannot be used."), { type: "danger" });
            return;
        }
        return super.onFileUploaded({ ...file, data, type: "image/jpeg" });
    }
}

registry.category("fields").add("pan_photo", { ...imageField, component: PhotoField });
