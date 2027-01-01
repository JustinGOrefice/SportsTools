import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import source from "../public/sw.js?raw";

// The service worker runs in a scope of its own, which jsdom has none of. These run its file
// with stand-ins for the parts of that scope it uses.

const ORIGIN = "https://app.example";
// What a tap on the weekly digest's notification opens (src/sportstools/push/digest.py).
const DIGEST = "/#/digest?week=15";

type Listener = (event: unknown) => void;

let listeners: Map<string, Listener>;
let shown: ReturnType<typeof vi.fn>;
let matchAll: ReturnType<typeof vi.fn>;
let openWindow: ReturnType<typeof vi.fn>;
let match: ReturnType<typeof vi.fn>;
let fetched: ReturnType<typeof vi.fn>;

beforeEach(() => {
  listeners = new Map();
  shown = vi.fn(() => Promise.resolve());
  matchAll = vi.fn(() => Promise.resolve([]));
  openWindow = vi.fn(() => Promise.resolve(null));
  match = vi.fn(() => Promise.resolve(undefined));
  fetched = vi.fn(() => Promise.reject(new TypeError("offline")));
  vi.stubGlobal("self", {
    addEventListener: (name: string, listener: Listener) => listeners.set(name, listener),
    location: { origin: ORIGIN },
    registration: { showNotification: shown },
    clients: { matchAll, openWindow },
  });
  vi.stubGlobal("caches", { match });
  vi.stubGlobal("fetch", fetched);
  // The file is the app's own, as it is served.
  (0, eval)(`(() => {${source}})()`);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Tell the worker of something, and wait for all it asks the browser to wait for. */
async function tell(name: string, event: Record<string, unknown>): Promise<void> {
  const waits: unknown[] = [];
  listeners.get(name)?.({ ...event, waitUntil: (wait: unknown) => waits.push(wait) });
  await Promise.all(waits);
}

/** Tap a notification that names `url`, and give what closing it was told. */
async function tap(url: unknown): Promise<ReturnType<typeof vi.fn>> {
  const close = vi.fn();
  await tell("notificationclick", { notification: { close, data: { url } } });
  return close;
}

describe("the service worker's notifications", () => {
  it("shows the digest as it was sent, with the page a tap opens", async () => {
    const sent = {
      title: "Week 15: 1 change to make",
      body: "Made-up League: 1 change (+9.9), win 40% → 55%",
      url: DIGEST,
      tag: "digest-2026-15",
    };

    await tell("push", { data: { json: () => sent } });

    expect(shown).toHaveBeenCalledWith(sent.title, {
      body: sent.body,
      icon: "/icon-192.png",
      data: { url: DIGEST },
      tag: sent.tag,
      renotify: true,
    });
  });

  it("opens the app on the page when it is closed", async () => {
    const close = await tap(DIGEST);

    expect(close).toHaveBeenCalledOnce();
    expect(openWindow).toHaveBeenCalledWith(`${ORIGIN}${DIGEST}`);
  });

  it("takes an open app to the page", async () => {
    const navigate = vi.fn(() => Promise.resolve(null));
    const focus = vi.fn(() => Promise.resolve({ navigate }));
    matchAll.mockResolvedValue([{ focus }]);

    await tap(DIGEST);

    expect(focus).toHaveBeenCalledOnce();
    expect(navigate).toHaveBeenCalledWith(`${ORIGIN}${DIGEST}`);
    expect(openWindow).not.toHaveBeenCalled();
  });

  it("opens a window when the open one cannot be moved to the page", async () => {
    const navigate = vi.fn(() => Promise.reject(new TypeError("not controlled")));
    matchAll.mockResolvedValue([{ focus: () => Promise.resolve({ navigate }) }]);

    await tap(DIGEST);

    expect(openWindow).toHaveBeenCalledWith(`${ORIGIN}${DIGEST}`);
  });

  it("answers the page's address with the kept app when the service cannot be reached", async () => {
    const kept = new Response("the kept app");
    match.mockResolvedValue(kept);
    const respondWith = vi.fn();
    // What a browser asks for: the part after the # stays on the phone, for the app to read.
    const url = new URL(DIGEST, ORIGIN);
    const request = { method: "GET", mode: "navigate", url: `${url.origin}${url.pathname}` };

    listeners.get("fetch")?.({ request, respondWith });

    expect(fetched).toHaveBeenCalledWith(request);
    expect(respondWith).toHaveBeenCalledOnce();
    expect(await respondWith.mock.calls[0]?.[0]).toBe(kept);
    expect(match).toHaveBeenCalledWith("/");
  });

  it("keeps no answer of the service's, so no digest is shown out of date", () => {
    const respondWith = vi.fn();

    listeners.get("fetch")?.({
      request: { method: "GET", mode: "cors", url: `${ORIGIN}/api/digest` },
      respondWith,
    });

    expect(respondWith).not.toHaveBeenCalled();
  });

  it.each([
    ["the leagues, which a digest sent before this page named", "/#/", "/#/"],
    ["the app for one that names no page", undefined, "/"],
    ["the app for one that names another site", "https://elsewhere.example/#/digest", "/"],
  ])("opens %s", async (_, url, opened) => {
    await tap(url);

    expect(openWindow).toHaveBeenCalledWith(`${ORIGIN}${opened}`);
  });
});
