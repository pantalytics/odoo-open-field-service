/* The page of today opens without a connection. In front of this come VERSION and FILES,
 * and the code that sends: see controllers/today.py. Nothing of a customer is in here. */
/* global VERSION, FILES, sendInBackground */
const PAGE = "/field-service/today";
const OURS = "pan-field-service-";
const CACHE = OURS + VERSION;

// The page and the files that belong to it, together or not at all: until then the page
// that is there stays.
self.addEventListener("install", (event) => {
    event.waitUntil(
        (async () => {
            const cache = await caches.open(CACHE);
            await cache.addAll(FILES);
            const page = await fetch(PAGE, { cache: "no-store" });
            if (!page.ok || page.redirected) {
                throw new Error("No page");
            }
            await cache.put(PAGE, page);
            await self.skipWaiting();
        })()
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        (async () => {
            const names = await caches.keys();
            const old = names.filter((name) => name.startsWith(OURS) && name !== CACHE);
            await Promise.all(old.map((name) => caches.delete(name)));
            await self.clients.claim();
        })()
    );
});

async function fromPhone(request, name) {
    const cache = await caches.open(CACHE);
    return (await cache.match(name)) || fetch(request);
}

self.addEventListener("fetch", (event) => {
    const { request } = event;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== self.location.origin) {
        return;
    }
    const path = url.pathname + url.search;
    if (request.mode === "navigate" && url.pathname === PAGE && !url.searchParams.has("debug")) {
        event.respondWith(fromPhone(request, PAGE));
    } else if (FILES.includes(path)) {
        event.respondWith(fromPhone(request, path));
    }
});

self.addEventListener("sync", (event) => {
    if (event.tag === "pan-fsm-send") {
        event.waitUntil(sendInBackground());
    }
});
