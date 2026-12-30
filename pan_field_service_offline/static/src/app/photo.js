const LARGEST = 1920; // as large as the server keeps it
const SMALL = 256;

function drawn(image, largest, quality) {
    const ratio = Math.min(1, largest / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio));
    const context = canvas.getContext("2d");
    context.fillStyle = "white"; // under what is transparent
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const data = canvas.toDataURL("image/jpeg", quality).split(",")[1];
    if (!data) {
        throw new Error("Nothing drawn");
    }
    return data;
}

/** As JPEG, to send and to show. Fails on what is no picture. */
export async function photoOf(file) {
    const url = URL.createObjectURL(file);
    try {
        const image = new Image();
        image.src = url;
        await image.decode();
        return { large: drawn(image, LARGEST, 0.85), small: drawn(image, SMALL, 0.8) };
    } finally {
        URL.revokeObjectURL(url);
    }
}

export function imageUrl(data) {
    const types = { "/": "jpeg", R: "gif", U: "webp" };
    return data ? `data:image/${types[data[0]] || "png"};base64,${data}` : "";
}
