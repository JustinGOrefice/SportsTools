// The service worker. It keeps the app's own files so the app opens when the service
// cannot be reached, and it never keeps an answer from /api: those are real league data,
// and a stale lineup call is worse than none. It also shows the notifications the service
// sends, such as the lineup alerts and the weekly digest.

// The number goes up when a kept file changes, here the manifest, so that a browser
// holding the last copy fetches the new one.
const CACHE = "sportstools-shell-v2";
const SHELL = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png"];

// Keep the app's files, with the script and styles its page names, so an app opened only once
// opens without the service too: the page is blank without them. All are kept or none is. The
// page is asked for anew, as one the browser held may name files the service no longer has.
async function keepShell() {
  const page = await fetch("/", { cache: "no-cache" });
  const named = (await page.text()).match(/\/assets\/[^"]+/g) ?? [];
  const cache = await caches.open(CACHE);
  await cache.addAll([...new Set([...SHELL, ...named])]);
}

self.addEventListener("install", (event) => {
  event.waitUntil(keepShell().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))),
      )
      .then(() => self.clients.claim()),
  );
});

async function keep(request, response) {
  if (response.ok) {
    const cache = await caches.open(CACHE);
    await cache.put(request, response.clone());
  }
  return response;
}

// What a proxy in front of the service answers while the service does not, as while it starts
// again after an update. The service never answers a page with these.
const FROM_PROXY = [502, 503, 504];

// The page itself: the newest copy when the service answers, the kept one when it does not,
// whether nothing answers or a proxy does in its place. Only the app's own page is kept as
// "/", so opening a file such as the icon in a tab cannot take its place.
async function page(request) {
  try {
    const response = await fetch(request);
    if (FROM_PROXY.includes(response.status)) return (await caches.match("/")) ?? response;
    const { pathname } = new URL(request.url);
    return pathname === "/" || pathname === "/index.html" ? keep("/", response) : response;
  } catch {
    const kept = await caches.match("/");
    if (kept) return kept;
    throw new Error("The service cannot be reached and no copy of the app is kept.");
  }
}

// Scripts and styles carry a hash of their contents in their names, so a kept copy is
// never out of date.
async function asset(request) {
  const kept = await caches.match(request);
  return kept ?? keep(request, await fetch(request));
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  event.respondWith(request.mode === "navigate" ? page(request) : asset(request));
});

// A notification from the alerts or digest watch, or the settings page's test
// (src/sportstools/push).
// Its JSON has a title, a body, the page a tap opens and a tag: a newer notification with
// the same tag takes the place of the one before, and still alerts.
function message(data) {
  try {
    const read = data ? data.json() : null;
    return typeof read === "object" && read !== null ? read : {};
  } catch {
    return {};
  }
}

self.addEventListener("push", (event) => {
  const sent = message(event.data);
  const text = (value) => (typeof value === "string" ? value : "");
  const options = {
    body: text(sent.body),
    icon: "/icon-192.png",
    data: { url: text(sent.url) || "/" },
  };
  if (text(sent.tag)) Object.assign(options, { tag: sent.tag, renotify: true });
  event.waitUntil(self.registration.showNotification(text(sent.title) || "SportsTools", options));
});

// A tap opens the page the notification names, in the app's window when one is open. Only
// a page of the app's own is opened.
async function show(url) {
  const [open] = await self.clients.matchAll({ type: "window" });
  if (open !== undefined) {
    try {
      const focused = await open.focus();
      return await focused.navigate(url);
    } catch {
      // A browser that cannot move the window to the page opens a new one instead.
    }
  }
  return self.clients.openWindow(url);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const asked = event.notification.data?.url;
  const url = new URL(typeof asked === "string" ? asked : "/", self.location.origin);
  const to = url.origin === self.location.origin ? url.href : new URL("/", self.location.origin).href;
  event.waitUntil(show(to));
});
