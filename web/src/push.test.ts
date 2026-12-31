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
  notifications: { key: pushKey, text: "1 device has them on.", devices: 1 },
};

/** A subscription as the browser keeps it, made with `key`. */
class Subscription {
  readonly options: { applicationServerKey: ArrayBuffer | null };
  readonly unsubscribe = vi.fn(() => Promise.resolve(true));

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
 * what it says when asked, and `subscription` what it is subscribed with.
 */
function browser({
  permission = "default",
  answer = "granted",
  registered = true,
  subscription = null,
}: {
  permission?: NotificationPermission;
  answer?: NotificationPermission;
  registered?: boolean;
  subscription?: Subscription | null;
} = {}) {
  let current = subscription;
  const pushManager = {
    getSubscription: vi.fn(() => Promise.resolve(current)),
    subscribe: vi.fn((options: { applicationServerKey: Uint8Array }) => {
      const key = btoa(String.fromCharCode(...options.applicationServerKey))
        .replace(/\+/g, "-")
        .replace(/\//g, "_")
        .replace(/=+$/, "");
      current = new Subscription(ENDPOINT, key);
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

    expect(await pushState(pushKey)).toBe("on");
  });

  it("is off with a subscription made with another key, or none", async () => {
    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, "AQID") });
    expect(await pushState(pushKey)).toBe("off");

    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, `C${"A".repeat(86)}`) });
    expect(await pushState(pushKey)).toBe("off");

    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, null) });
    expect(await pushState(pushKey)).toBe("off");
  });
});

describe("turnOn", () => {
  it("subscribes with the service's key and gives the service the subscription", async () => {
    const { pushManager, requestPermission } = browser();
    const asked = serve({ "POST /api/push/devices": CHANGED });

    expect(await turnOn(pushKey)).toEqual({ state: "on", changed: CHANGED });

    expect(requestPermission).toHaveBeenCalledTimes(1);
    const [options] = pushManager.subscribe.mock.calls[0] ?? [];
    expect(options).toEqual({ userVisibleOnly: true, applicationServerKey: decode(pushKey) });
    expect(asked).toEqual(["POST /api/push/devices"]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({
      endpoint: ENDPOINT,
      keys: { p256dh: "BDevice", auth: "secret" },
    });
  });

  it("keeps a subscription made with the same key", async () => {
    const kept = new Subscription(ENDPOINT, pushKey);
    const { pushManager } = browser({ permission: "granted", subscription: kept });
    serve({ "POST /api/push/devices": CHANGED });

    expect((await turnOn(pushKey)).state).toBe("on");

    expect(pushManager.subscribe).not.toHaveBeenCalled();
    expect(kept.unsubscribe).not.toHaveBeenCalled();
  });

  it("takes a subscription made with another key out of the service, then drops it", async () => {
    const old = new Subscription(OLD, "AQID");
    const { pushManager } = browser({ permission: "granted", subscription: old });
    const asked = serve({
      "POST /api/push/devices/remove": { ...CHANGED, text: "Notifications are off for this device." },
      "POST /api/push/devices": CHANGED,
    });

    expect(await turnOn(pushKey)).toEqual({ state: "on", changed: CHANGED });

    expect(asked).toEqual(["POST /api/push/devices/remove", "POST /api/push/devices"]);
    expect(JSON.parse(String(bodiesSent()[0]))).toEqual({ endpoint: OLD });
    expect(JSON.parse(String(bodiesSent()[1]))).toMatchObject({ endpoint: ENDPOINT });
    expect(old.unsubscribe).toHaveBeenCalledTimes(1);
    expect(pushManager.subscribe).toHaveBeenCalledTimes(1);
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
    browser({ permission: "granted", subscription: new Subscription(ENDPOINT, pushKey, null) });
    serve({ "POST /api/push/devices": CHANGED });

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
      "POST /api/push/devices": new Refusal(
        422,
        "This browser's push service is not one the app sends to: those of Chrome, Firefox, Safari and Edge.",
      ),
    });

    const refused = turnOn(pushKey);

    await expect(refused).rejects.toBeInstanceOf(ApiError);
    await expect(refused).rejects.toThrow("is not one the app sends to");
    expect(now()?.unsubscribe).toHaveBeenCalledTimes(1);
  });

  it("gives the service's refusal even when dropping the subscription fails", async () => {
    const kept = new Subscription(ENDPOINT, pushKey);
    kept.unsubscribe.mockRejectedValue(new Error("The push service cannot be reached."));
    browser({ permission: "granted", subscription: kept });
    serve({ "POST /api/push/devices": new Refusal(503, "This device cannot be kept now: locked.") });

    await expect(turnOn(pushKey)).rejects.toThrow("This device cannot be kept now: locked.");
    expect(kept.unsubscribe).toHaveBeenCalledTimes(1);
  });
});

describe("turnOff", () => {
  it("tells the service, then drops the subscription", async () => {
    const kept = new Subscription(ENDPOINT, pushKey);
    browser({ permission: "granted", subscription: kept });
    const off = { ...CHANGED, text: "Notifications are off for this device." };
    const asked = serve({ "POST /api/push/devices/remove": off });

    expect(await turnOff()).toEqual(off);

    expect(asked).toEqual(["POST /api/push/devices/remove"]);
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
