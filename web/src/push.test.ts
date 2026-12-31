import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import { pushKey } from "./fixtures";
import {
  decode,
  NO_WORKER,
  NOT_SUBSCRIBED,
  pushState,
  sendTest,
  supported,
  turnOff,
  turnOn,
} from "./push";
import { bodiesSent, Refusal, serve } from "./testing";

const ENDPOINT = "https://fcm.googleapis.com/fcm/send/made-up";
const OLD = "https://fcm.googleapis.com/fcm/send/made-up-old";
const CHANGED = {
  text: "Notifications are on for this device. Send a test to see one.",
  on: true,
  notifications: { key: pushKey, text: "1 device has them on.", devices: 1 },
};
const OFF = { ...CHANGED, text: "Notifications are off for this device.", on: false };
const CHECK = "POST /api/push/devices/check";
const ADD = "POST /api/push/devices";
const REMOVE = "POST /api/push/devices/remove";

/** A subscription as the browser keeps it, made with `key`. */
class Subscription {
  readonly options: { applicationServerKey: ArrayBuffer | null };
  dropped = false;
  readonly unsubscribe = vi.fn(() => {
    this.dropped = true;
    return Promise.resolve(true);
  });

  constructor(
    readonly endpoint: string,
    key: string | null,
    /** The keys the browser gives with it. Null for one that gives none. */
    private readonly keys: Record<string, string> | null = { p256dh: "BDevice", auth: "secret" },
  ) {
    this.options = { applicationServerKey: key === null ? null : decode(key).buffer };
  }

  toJSON() {
    return this.keys === null ? { endpoint: this.endpoint } : { endpoint: this.endpoint, keys: this.keys };
  }
}

/**
 * A browser that can get notifications. `permission` is what it has said so far, `answer`
 * what it says when asked, and `subscription` what it is subscribed with. Asked to subscribe, it
 * gives that one again until it is dropped, as browsers do, and then `next`, or a new one.
 */
function browser({
  permission = "default",
  answer = "granted",
  registered = true,
  subscription = null,
  next = null,
}: {
  permission?: NotificationPermission;
  answer?: NotificationPermission;
  registered?: boolean;
  subscription?: Subscription | null;
  next?: Subscription | null;
} = {}) {
  let current = subscription;
  const held = () => (current === null || current.dropped ? null : current);
  const pushManager = {
    getSubscription: vi.fn(() => Promise.resolve(held())),
    subscribe: vi.fn((options: { applicationServerKey: Uint8Array }) => {
      const again = held();
      if (again !== null) return Promise.resolve(again);
      const key = btoa(String.fromCharCode(...options.applicationServerKey))
        .replace(/\+/g, "-")
        .replace(/\//g, "_")
        .replace(/=+$/, "");
      current = next ?? new Subscription(ENDPOINT, key);
      return Promise.resolve(current);
    }),
  };
  const registration = { pushManager };
  const requestPermission = vi.fn(() => Promise.resolve(answer));
  vi.stubGlobal("PushManager", vi.fn());
  vi.stubGlobal("Notification", { permission, requestPermission });
  Object.defineProperty(navigator, "serviceWorker", {
    value: {
      getRegistration: () => Promise.resolve(registered ? registration : undefined),
      ready: Promise.resolve(registration),
    },
    configurable: true,
  });
  return { pushManager, requestPermission, now: () => current };
}

/**
 * A service that has only the devices given to it, and does not answer the first of those until
 * `answer` is called.
 */
function slowToAdd() {
  const asked: string[] = [];
  const devices = new Set<string>();
  let answer: () => void = () => undefined;
  const told = new Promise<void>((resolve) => {
    answer = resolve;
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const call = `POST ${typeof input === "string" ? input : ""}`;
    const sent = typeof init?.body === "string" ? init.body : "";
    const { endpoint } = JSON.parse(sent) as { endpoint: string };
    asked.push(call);
    if (call === CHECK) return new Response(JSON.stringify({ on: devices.has(endpoint) }));
    await told;
    devices.add(endpoint);
    return new Response(JSON.stringify(CHANGED));
  });
  return { asked, answer };
}

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

describe("decode", () => {
  it("reads base64url, padded or not", () => {
    expect([...decode("AQID")]).toEqual([1, 2, 3]);
    expect([...decode("-_8")]).toEqual([251, 255]);
    expect([...decode("AQ==")]).toEqual([1]);
    expect(decode(pushKey)).toHaveLength(65);
  });
});

describe("pushState", () => {
  it("is unsupported in a browser without push, as Safari in a tab on an iPhone", async () => {
    expect(supported()).toBe(false);
    expect(await pushState(pushKey)).toBe("unsupported");
  });

  it("is blocked when the person said no", async () => {
    browser({ permission: "denied" });

    expect(supported()).toBe(true);
    expect(await pushState(pushKey)).toBe("blocked");
  });

  it("is off until the person has said yes", async () => {
    browser({ permission: "default", subscription: new Subscription(ENDPOINT, pushKey) });

    expect(await pushState(pushKey)).toBe("off");
  });

  it("is off with no subscription, or no service worker", async () => {
    browser({ permission: "granted" });
    expect(await pushState(pushKey)).toBe("off");

    browser({ permission: "granted", registered: false });
    expect(await pushState(pushKey)).toBe("off");
  });

  it("is on with a subscription made with the service's key", async () => {
    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, pushKey) });
    const asked = serve({ [CHECK]: { on: true } });

    expect(await pushState(pushKey)).toBe("on");

    expect(asked).toEqual([CHECK]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: ENDPOINT });
  });

  it("is off with a subscription the service no longer has", async () => {
    const held = new Subscription(ENDPOINT, pushKey);
    browser({ permission: "granted", subscription: held });
    serve({ [CHECK]: { on: false } });

    expect(await pushState(pushKey)).toBe("off");

    // Looking changes nothing: turning them on drops it.
    expect(held.unsubscribe).not.toHaveBeenCalled();
  });

  it("goes by the browser when the service cannot say", async () => {
    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, pushKey) });

    serve({ [CHECK]: new Refusal(503, "The devices cannot be read now: locked.") });
    expect(await pushState(pushKey)).toBe("on");

    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    expect(await pushState(pushKey)).toBe("on");
  });

  it("is off with a subscription made with another key, or none", async () => {
    const asked = serve({ [CHECK]: { on: true } });

    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, "AQID") });
    expect(await pushState(pushKey)).toBe("off");

    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, `C${"A".repeat(86)}`) });
    expect(await pushState(pushKey)).toBe("off");

    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, null) });
    expect(await pushState(pushKey)).toBe("off");
    // Off by the browser alone, so there is nothing to ask the service.
    expect(asked).toEqual([]);
  });
});

describe("turnOn", () => {
  it("subscribes with the service's key and gives the service the subscription", async () => {
    const { pushManager, requestPermission } = browser();
    const asked = serve({ [ADD]: CHANGED });

    expect(await turnOn(pushKey)).toEqual({ state: "on", changed: CHANGED });

    expect(requestPermission).toHaveBeenCalledTimes(1);
    const [options] = pushManager.subscribe.mock.calls[0] ?? [];
    expect(options).toEqual({ userVisibleOnly: true, applicationServerKey: decode(pushKey) });
    expect(asked).toEqual([ADD]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({
      endpoint: ENDPOINT,
      keys: { p256dh: "BDevice", auth: "secret" },
    });
  });

  it("asks for permission first of all, as Safari needs while the press is handled", async () => {
    const { pushManager, requestPermission } = browser({ subscription: new Subscription(OLD, pushKey) });
    const asked = serve({ [CHECK]: { on: false }, [ADD]: CHANGED });

    const turning = turnOn(pushKey);

    // Before anything was waited for.
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(pushManager.getSubscription).not.toHaveBeenCalled();
    expect(asked).toEqual([]);
    expect((await turning).state).toBe("on");
  });

  it("makes a new subscription in place of one that has ended", async () => {
    const old = new Subscription(OLD, pushKey);
    const { pushManager } = browser({ permission: "granted", subscription: old });
    const asked = serve({ [CHECK]: { on: false }, [ADD]: CHANGED });

    expect(await turnOn(pushKey)).toEqual({ state: "on", changed: CHANGED });

    // The service does not have the old one, so there is nothing to take out of it.
    expect(asked).toEqual([CHECK, ADD]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: OLD });
    expect(JSON.parse(String(bodiesSent()[1]))).toMatchObject({ endpoint: ENDPOINT });
    expect(old.unsubscribe).toHaveBeenCalledTimes(1);
    expect(pushManager.subscribe).toHaveBeenCalledTimes(1);

    // So the device is on when the page is opened again.
    serve({ [CHECK]: { on: true } });
    expect(await pushState(pushKey)).toBe("on");
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: ENDPOINT });
  });

  it.each([
    ["the service's key", pushKey],
    ["another key", "AQID"],
  ])("takes one made with %s out of the service first when it has it", async (_, key) => {
    const old = new Subscription(OLD, key);
    const { pushManager } = browser({ permission: "granted", subscription: old });
    const asked = serve({ [CHECK]: { on: true }, [REMOVE]: OFF, [ADD]: CHANGED });

    expect(await turnOn(pushKey)).toEqual({ state: "on", changed: CHANGED });

    expect(asked).toEqual([CHECK, REMOVE, ADD]);
    expect(JSON.parse(String(bodiesSent()[1]))).toEqual({ endpoint: OLD });
    expect(JSON.parse(String(bodiesSent()[2]))).toMatchObject({ endpoint: ENDPOINT });
    expect(old.unsubscribe).toHaveBeenCalledTimes(1);
    expect(pushManager.subscribe).toHaveBeenCalledTimes(1);
  });

  it("keeps the subscription when the service cannot take it out", async () => {
    const old = new Subscription(OLD, "AQID");
    const { pushManager } = browser({ permission: "granted", subscription: old });
    serve({
      [CHECK]: { on: true },
      [REMOVE]: new Refusal(503, "This device cannot be taken out now: locked."),
    });

    await expect(turnOn(pushKey)).rejects.toThrow("cannot be taken out now");

    expect(old.unsubscribe).not.toHaveBeenCalled();
    expect(pushManager.subscribe).not.toHaveBeenCalled();
  });

  it("turns nothing off in the service when the browser cannot subscribe anew", async () => {
    const { pushManager } = browser({
      permission: "granted",
      subscription: new Subscription(OLD, pushKey),
    });
    pushManager.subscribe.mockRejectedValue(new Error("The push service cannot be reached."));
    const asked = serve({ [CHECK]: { on: false } });

    await expect(turnOn(pushKey)).rejects.toThrow("The push service cannot be reached.");

    // So its warning that the last device was dropped stays.
    expect(asked).toEqual([CHECK]);
  });

  it("keeps a subscription made with another key when the service cannot be told", async () => {
    const old = new Subscription(OLD, "AQID");
    const { pushManager } = browser({ permission: "granted", subscription: old });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(turnOn(pushKey)).rejects.toThrow("cannot be reached");

    // So the next press can still name it to the service.
    expect(old.unsubscribe).not.toHaveBeenCalled();
    expect(pushManager.subscribe).not.toHaveBeenCalled();
  });

  it("sends empty keys when the browser gives none, for the service to refuse", async () => {
    browser({ permission: "granted", next: new Subscription(ENDPOINT, pushKey, null) });
    serve({ [ADD]: CHANGED });

    await turnOn(pushKey);

    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({
      endpoint: ENDPOINT,
      keys: { p256dh: "", auth: "" },
    });
  });

  it("is blocked when the person says no, and sends nothing", async () => {
    const { pushManager } = browser({ answer: "denied" });
    const asked = serve({});

    expect(await turnOn(pushKey)).toEqual({ state: "blocked", changed: null });

    expect(pushManager.subscribe).not.toHaveBeenCalled();
    expect(asked).toEqual([]);
  });

  it("stays off when the prompt is closed without an answer", async () => {
    const { pushManager } = browser({ answer: "default" });

    expect(await turnOn(pushKey)).toEqual({ state: "off", changed: null });

    expect(pushManager.subscribe).not.toHaveBeenCalled();
  });

  it("says so when the app has no service worker", async () => {
    browser({ registered: false });

    await expect(turnOn(pushKey)).rejects.toThrow(NO_WORKER);
  });

  it("drops the subscription when the service refuses it", async () => {
    const { now } = browser();
    serve({
      [ADD]: new Refusal(
        422,
        "This browser's push service is not one the app sends to: those of Chrome, Firefox, Safari and Edge.",
      ),
    });

    const refused = turnOn(pushKey);

    await expect(refused).rejects.toBeInstanceOf(ApiError);
    await expect(refused).rejects.toThrow("is not one the app sends to");
    expect(now()?.unsubscribe).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["is lost on the way", () => Promise.reject(new TypeError("Failed to fetch"))],
    ["is cut short", () => Promise.resolve(new Response('{"text": "Notif'))],
    ["comes from a proxy that lost it", () => Promise.resolve(new Response("", { status: 502 }))],
  ])("keeps the new subscription when the service's answer %s", async (_, lost) => {
    const { now } = browser({ permission: "granted" });
    vi.spyOn(globalThis, "fetch").mockImplementation(lost);

    await expect(turnOn(pushKey)).rejects.toThrow();

    // The service may have it by now, and would go on counting a device that gets nothing.
    expect(now()?.dropped).toBe(false);
    serve({ [CHECK]: { on: true } });
    expect(await pushState(pushKey)).toBe("on");
    serve({ [CHECK]: { on: false } });
    expect(await pushState(pushKey)).toBe("off");
  });

  it("makes one subscription when pressed again after the page was left and opened again", async () => {
    const { pushManager } = browser({
      permission: "granted",
      subscription: new Subscription(OLD, pushKey),
    });
    const { asked, answer } = slowToAdd();
    const first = turnOn(pushKey);
    await vi.waitFor(() => {
      expect(asked).toContain(ADD);
    });

    // The page opened again, and a press of the button on it, before the service has answered.
    const reopened = pushState(pushKey);
    const second = turnOn(pushKey);
    await new Promise((resolve) => setTimeout(resolve, 20));
    answer();

    expect(await first).toEqual({ state: "on", changed: CHANGED });
    expect(await second).toEqual({ state: "on", changed: CHANGED });
    expect(await reopened).toBe("on");
    expect(pushManager.subscribe).toHaveBeenCalledTimes(1);
    expect(asked).toEqual([CHECK, ADD, CHECK]);
  });

  it("starts anew once the last press is answered, whatever came of it", async () => {
    const { pushManager } = browser({ permission: "granted" });
    serve({ [ADD]: new Refusal(503, "This device cannot be kept now: locked.") });
    const refused = turnOn(pushKey);
    const reopened = pushState(pushKey);
    await expect(refused).rejects.toThrow("cannot be kept now");
    expect(await reopened).toBe("off");

    serve({ [ADD]: CHANGED });

    expect((await turnOn(pushKey)).state).toBe("on");
    expect(pushManager.subscribe).toHaveBeenCalledTimes(2);
  });

  it("gives the service's refusal even when dropping the subscription fails", async () => {
    const made = new Subscription(ENDPOINT, pushKey);
    made.unsubscribe.mockRejectedValue(new Error("The push service cannot be reached."));
    browser({ permission: "granted", next: made });
    serve({ [ADD]: new Refusal(503, "This device cannot be kept now: locked.") });

    await expect(turnOn(pushKey)).rejects.toThrow("This device cannot be kept now: locked.");
    expect(made.unsubscribe).toHaveBeenCalledTimes(1);
  });
});

describe("turnOff", () => {
  it("tells the service, then drops the subscription", async () => {
    const kept = new Subscription(ENDPOINT, pushKey);
    browser({ permission: "granted", subscription: kept });
    const asked = serve({ [REMOVE]: OFF });

    expect(await turnOff()).toEqual(OFF);

    expect(asked).toEqual([REMOVE]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: ENDPOINT });
    expect(kept.unsubscribe).toHaveBeenCalledTimes(1);
  });

  it("keeps the subscription when the service cannot be told", async () => {
    const kept = new Subscription(ENDPOINT, pushKey);
    browser({ permission: "granted", subscription: kept });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(turnOff()).rejects.toThrow("cannot be reached");

    expect(kept.unsubscribe).not.toHaveBeenCalled();
  });

  it("says so when this device has no subscription", async () => {
    browser({ permission: "granted" });

    await expect(turnOff()).rejects.toThrow(NOT_SUBSCRIBED);
  });
});

describe("sendTest", () => {
  it("asks the service to send this device a test", async () => {
    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, pushKey) });
    const sent = { ...CHANGED, text: "Sent to 1 device." };
    const asked = serve({ "POST /api/push/test": sent });

    expect(await sendTest()).toEqual(sent);

    expect(asked).toEqual(["POST /api/push/test"]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: ENDPOINT });
  });

  it("says so when this device has no subscription", async () => {
    browser({ permission: "granted", registered: false });

    await expect(sendTest()).rejects.toThrow(NOT_SUBSCRIBED);
  });
});
