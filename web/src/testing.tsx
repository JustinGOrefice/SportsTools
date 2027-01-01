// What the tests share: a made-up service to answer the app, and ways to open a page.

import { act, render } from "@testing-library/react";
import { vi } from "vitest";

import { paths } from "./api";
import { App } from "./App";
import { notice } from "./fixtures";

// The headers of the requests the last `serve` recorded.
let sent: (HeadersInit | undefined)[] = [];
// The bodies of the requests the last `serve` recorded, as sent.
let bodies: unknown[] = [];

/** An answer the service refuses with, in its own words. */
export class Refusal {
  constructor(
    readonly status: number,
    readonly detail: string,
    /** Anything else the service sends with the error, such as a link to a review. */
    readonly extra: Record<string, unknown> = {},
  ) {}
}

/** What Caddy answers in the service's place while it is away, as while it starts again. */
export const AWAY = Symbol("away");

/** An answer for the table that does not come until `give` says what it is. */
export function held(): { answer: Promise<unknown>; give: (body: unknown) => void } {
  let give: (body: unknown) => void = () => undefined;
  const answer = new Promise<unknown>((resolve) => {
    give = resolve;
  });
  return { answer, give };
}

function respond(body: unknown): Response {
  if (body === undefined) {
    return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
  }
  if (body === AWAY) return new Response("", { status: 502 });
  if (body instanceof Refusal) {
    const { status, detail, extra } = body;
    return new Response(JSON.stringify({ detail, ...extra }), { status });
  }
  return new Response(JSON.stringify(body));
}

/**
 * Answer each address the app asks for from a table, and record what was asked.
 *
 * A read is recorded and answered by its address alone, and anything else with its method
 * in front, as in "POST /api/promos/prices". An address the table lacks answers 404.
 *
 * The notice under every page is asked for when the app opens. It is answered from
 * the fixture and left out of the record, so a test lists only what its page asked for.
 * A table that answers the notice itself has it recorded like any other address.
 */
export function serve(answers: Record<string, unknown>): string[] {
  const asked: string[] = [];
  sent = [];
  bodies = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const address = typeof input === "string" ? input : "";
    const method = init?.method ?? "GET";
    const key = method === "GET" ? address : `${method} ${address}`;
    if (key === paths.notice && !(key in answers)) {
      return Promise.resolve(new Response(JSON.stringify(notice)));
    }
    asked.push(key);
    sent.push(init?.headers);
    bodies.push(init?.body);
    const body = answers[key];
    return body instanceof Promise ? body.then(respond) : Promise.resolve(respond(body));
  });
  return asked;
}

/** The headers each recorded request carried, in the order they were made. */
export function headersSent(): (HeadersInit | undefined)[] {
  return sent;
}

/** The body each recorded request carried, in the order they were made. */
export function bodiesSent(): unknown[] {
  return bodies;
}

/** Open the app at an address. */
export function open(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

/** Follow a link to another address of the app. */
export function follow(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}
