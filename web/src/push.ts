// Notifications on this device. The browser subscribes through its own push service with
// the public half of the service's key, and the service keeps the subscription so that the
// alerts and digest watches can send the lineup alerts and the weekly digest to it. The
// service worker (public/sw.js) shows what comes. Only the browser knows whether this
// device is subscribed, so this file asks it, and the wording for what the browser says is
// the page's own. The browser may go on holding a subscription that its push service has
// ended, whose device the service has dropped, so the service is asked whether it still has
// this one.

import { paths, post } from "./api";
import type { KeptDevice, NotificationsChanged } from "./types";

/**
 * Where this device stands. `unsupported`: the browser cannot get notifications from a web
 * app, as Safari on an iPhone cannot until the app is on the home screen. `blocked`: the
 * person said no, and only the browser's settings can undo it.
 */
export type PushState = "unsupported" | "blocked" | "off" | "on";

/** What came of pressing Turn on: where the device stands, and the service's answer. */
export interface TurnedOn {
  state: PushState;
  /** Null when the browser was not allowed to show notifications, so nothing was sent. */
  changed: NotificationsChanged | null;
}

export const NO_WORKER =
  "The app's service worker is not running in this browser, so it cannot show notifications. Open the app over https, as the Web App guide's On a phone section explains, and reload the page.";

export const NOT_SUBSCRIBED = "This device does not have notifications turned on. Turn them on first.";

/** Whether this browser can get notifications from a web app at all. */
export function supported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

/** The bytes of a key in base64url, padded or not. */
export function decode(text: string): Uint8Array<ArrayBuffer> {
  const base64 = text.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
  return Uint8Array.from(atob(padded), (character) => character.charCodeAt(0));
}

/** Whether a subscription was made with this key, and not one the service had before. */
function madeWith(subscription: PushSubscription, key: string): boolean {
  const made = subscription.options.applicationServerKey;
  if (made === null) return false;
  const want = decode(key);
  const have = new Uint8Array(made);
  return have.length === want.length && have.every((byte, index) => byte === want[index]);
}

/** The service worker's registration. The app only registers one when it is built. */
async function registration(): Promise<ServiceWorkerRegistration> {
  const found = await navigator.serviceWorker.getRegistration();
  if (found === undefined) throw new Error(NO_WORKER);
  return navigator.serviceWorker.ready;
}

async function subscribed(): Promise<PushSubscription | null> {
  const found = await navigator.serviceWorker.getRegistration();
  return found === undefined ? null : found.pushManager.getSubscription();
}

/** Whether the service has this subscription as a device with notifications on. */
async function kept(subscription: PushSubscription): Promise<boolean> {
  const { on } = await post<KeptDevice>(paths.pushCheck, { endpoint: subscription.endpoint });
  return on;
}

/**
 * Where this device stands with the service's `key`. One that the service does not have is
 * off, whatever the browser holds, as nothing is sent to it. When the service cannot say, the
 * browser's word stands.
 */
export async function pushState(key: string): Promise<PushState> {
  if (!supported()) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  if (Notification.permission !== "granted") return "off";
  const subscription = await subscribed();
  // A subscription made with a key the service no longer has reaches nothing.
  if (subscription === null || !madeWith(subscription, key)) return "off";
  try {
    return (await kept(subscription)) ? "on" : "off";
  } catch {
    return "on";
  }
}

/**
 * Ask to show notifications, subscribe with the service's `key` and give the service the
 * subscription. A subscription the service refuses is dropped again, so the page does not
 * show this device as on when nothing can reach it.
 *
 * The subscription is always a new one. One the browser still holds may have ended, or was
 * made with a key the service had before, and the browser would give it again. So it is
 * dropped, and taken out of the service first if that has it: once the browser has dropped it,
 * no button on this device could, and the service would go on counting it as a device that gets
 * nothing. The service is only told of one it has, as turning one off ends its warning that the
 * last device was dropped, which is to stay until this device is on.
 */
export async function turnOn(key: string): Promise<TurnedOn> {
  // First of all: Safari only asks while the button press is still being handled.
  const allowed = await Notification.requestPermission();
  if (allowed === "denied") return { state: "blocked", changed: null };
  if (allowed !== "granted") return { state: "off", changed: null };
  const { pushManager } = await registration();
  const held = await pushManager.getSubscription();
  if (held !== null) {
    if (await kept(held)) {
      await post<NotificationsChanged>(paths.pushRemove, { endpoint: held.endpoint });
    }
    await held.unsubscribe();
  }
  const subscription = await pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: decode(key),
  });
  const { keys } = subscription.toJSON();
  try {
    const changed = await post<NotificationsChanged>(paths.pushDevices, {
      endpoint: subscription.endpoint,
      keys: { p256dh: keys?.p256dh ?? "", auth: keys?.auth ?? "" },
    });
    return { state: "on", changed };
  } catch (error) {
    await subscription.unsubscribe().catch(() => false);
    throw error;
  }
}

/** Stop the service sending to this device, then drop the subscription. */
export async function turnOff(): Promise<NotificationsChanged> {
  const subscription = await subscribed();
  if (subscription === null) throw new Error(NOT_SUBSCRIBED);
  // The service first: if it cannot be reached, nothing has changed and the button stays.
  const changed = await post<NotificationsChanged>(paths.pushRemove, {
    endpoint: subscription.endpoint,
  });
  await subscription.unsubscribe();
  return changed;
}

/**
 * Ask the service to send this device a test. Its answer says whether the device still has
 * notifications on, as it does not once its push service says that they have ended.
 */
export async function sendTest(): Promise<NotificationsChanged> {
  const subscription = await subscribed();
  if (subscription === null) throw new Error(NOT_SUBSCRIBED);
  return post<NotificationsChanged>(paths.pushTest, { endpoint: subscription.endpoint });
}
