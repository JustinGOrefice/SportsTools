import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { address, ANSWER_LOST, ApiError, get, LOGGED_OUT, paths, post, unreachable } from "./api";
import { kept } from "./fixtures";

function answer(body: unknown, status = 200): Response {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
}

describe("get", () => {
  it("reads a report from the app's own origin", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ week: 15 }));

    await expect(get(paths.overview)).resolves.toEqual({ week: 15 });

    expect(fetch).toHaveBeenCalledWith("/api/overview", { headers: { Accept: "application/json" } });
  });

  it("asks for Sleeper to be read again on a refresh", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({}));

    await get(paths.lineup("8001"), { refresh: true });

    expect(fetch.mock.calls[0]?.[0]).toBe("/api/leagues/8001/lineup?refresh=true");
  });

  it("asks for a week, and for both a week and a refresh", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(answer({})));

    await get(paths.overview, { week: 14 });
    await get(paths.overview, { week: 14, refresh: true });
    await get(paths.overview, { week: undefined });

    expect(fetch.mock.calls.map(([asked]) => asked)).toEqual([
      "/api/overview?week=14",
      "/api/overview?week=14&refresh=true",
      "/api/overview",
    ]);
  });

  it("never sends the header that lets a POST through", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({}));

    await get(paths.promos);

    expect(fetch.mock.calls[0]?.[1]).toEqual({ headers: { Accept: "application/json" } });
  });

  it("gives the service's own words for an error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "No Sleeper username is set." }, 503));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 503, message: "No Sleeper username is set." });
    expect(error).toHaveProperty("review", null);
  });

  it("keeps the link to a review the service gives with an error", async () => {
    const review = { season: 2026, week: 8, text: "Review the lineup you set in week 8" };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "Week 8 is over.", review }, 404));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status: 404, message: "Week 8 is over.", review });
  });

  it.each([
    ["a season that is not a number", { season: "2026", week: 8, text: "Review" }],
    ["a week that is not a number", { season: 2026, week: "8", text: "Review" }],
    ["no text", { season: 2026, week: null }],
    ["not an object", "Review"],
  ])("leaves out a review link with %s", async (_, review) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "Week 8 is over.", review }, 404));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ message: "Week 8 is over.", review: null });
  });

  it("keeps the dynasty leagues that go on once a season is over", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "It is over.", kept }, 404));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ message: "It is over.", kept });
  });

  it.each([
    ["no text", { leagues: kept.leagues }],
    ["no list", { text: kept.text, leagues: "Everlasting League" }],
    ["a league without a name", { text: kept.text, leagues: [{ league_id: "1" }] }],
    ["not an object", "Everlasting League"],
  ])("leaves out the leagues that go on with %s", async (_, found) => {
    const body = { detail: "It is over.", kept: found };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer(body, 404));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ message: "It is over.", kept: null });
  });

  it.each([
    ["not JSON", "Internal Server Error"],
    ["JSON without a detail", { error: "x" }],
    ["a detail that is not text", { detail: [{ msg: "x" }] }],
    ["JSON that is not an object", null],
  ])("falls back to the status for an error that is %s", async (_, body) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer(body, 500));

    await expect(get(paths.overview)).rejects.toThrow("The service answered with an error (HTTP 500).");
  });

  it.each([
    ["nothing, as Caddy does", 502, ""],
    ["a page of its own", 503, "<html><h1>503 Service Temporarily Unavailable</h1></html>"],
    ["JSON without a detail", 504, { error: "timeout" }],
  ])("says to wait when a proxy answers for the service with %s", async (_, status, body) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer(body, status));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toMatchObject({
      status,
      message:
        "The server was reached, but the service on it is not answering. It may be starting again, as after an update: wait a minute and try again.",
    });
  });

  it("says how to start the service when it cannot be reached on its own computer", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    const error = await get(paths.settings).catch((caught: unknown) => caught);

    // The tests' own page is at localhost.
    expect(error).toMatchObject({ status: 0, message: unreachable("localhost", true) });
    expect((error as ApiError).message).toContain("uv run sportstools serve");
  });
});

/** An answer whose connection is lost half way through its body. */
function cutOff(): Response {
  const half = new TextEncoder().encode('{"week":');
  return new Response(
    new ReadableStream({
      start: (body) => {
        body.enqueue(half);
      },
      pull: (body) => {
        body.error(new TypeError("Failed to fetch"));
      },
    }),
  );
}

describe("a request from a phone on the hosted app", () => {
  let online = true;
  beforeEach(() => {
    online = true;
    vi.stubGlobal("location", { hostname: "leagues.example" });
    vi.spyOn(navigator, "onLine", "get").mockImplementation(() => online);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("says what to check there when nothing answers", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const message = unreachable("leagues.example", true);

    await expect(get(paths.settings)).rejects.toMatchObject({ status: 0, message });
    expect(message).toContain("this device's certificate");
  });

  it("says that the phone is offline when it is", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    online = false;
    const message = unreachable("leagues.example", false);

    await expect(get(paths.settings)).rejects.toMatchObject({ status: 0, message });
    expect(message).toContain("seems to be offline");
  });

  it("says the same when the connection is lost while an answer arrives", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(cutOff()));

    const error = await get(paths.settings).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, message: unreachable("leagues.example", true) });
  });
});

describe("a form whose answer was lost", () => {
  const FIRST = "This may have gone through. Look before you try again.";
  const ON_SERVER =
    "The service cannot be reached. Check this device's connection, then wait a minute and look. If that does not help, check that this device's certificate is installed and has not run out.";
  const AWAY =
    "The server was reached, but the service on it is not answering. It may be starting again, as after an update: wait a minute and look.";

  const nothing = () => Promise.reject(new TypeError("Failed to fetch"));
  const proxy = (status: number, body: unknown) => () => Promise.resolve(answer(body, status));

  const NOW = Date.parse("2026-12-17T12:00:00Z");

  let listening = new AbortController();
  // When each answer was lost, as the pages are told.
  let heard: unknown[] = [];
  beforeEach(() => {
    vi.spyOn(Date, "now").mockReturnValue(NOW);
    listening = new AbortController();
    heard = [];
    window.addEventListener(
      ANSWER_LOST,
      (event) => {
        heard.push(event instanceof CustomEvent ? event.detail : null);
      },
      { signal: listening.signal },
    );
  });
  afterEach(() => {
    listening.abort();
    vi.unstubAllGlobals();
  });

  /** The app opened at `host`, on a device that says whether it is online. */
  function openedAt(host: string, online = true) {
    vi.stubGlobal("location", { hostname: host });
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(online);
  }

  it.each([
    [
      "on the service's own computer",
      "localhost",
      true,
      "The service cannot be reached. Start it with `uv run sportstools serve` and look.",
    ],
    [
      "on a home network",
      "192.0.2.10",
      true,
      "The service cannot be reached. Check that this device is on the same network as the computer the service runs on, and that the service is running there. If both are so, its certificate may have run out.",
    ],
    ["on a server", "leagues.example", true, ON_SERVER],
    [
      // It may have been online when the form was sent.
      "on a device that is offline now",
      "leagues.example",
      false,
      "The service cannot be reached: this device seems to be offline. Connect it and look.",
    ],
  ])("says to look first, then what to check, when nothing came back %s", async (_, host, online, check) => {
    openedAt(host, online);
    vi.spyOn(globalThis, "fetch").mockImplementation(nothing);

    const error = await post(paths.bets, {}).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, lostAt: NOW, message: `${FIRST} ${check}` });
    expect(heard).toEqual([NOW]);
  });

  it.each([
    ["nothing, as Caddy does", 502, ""],
    ["a page of its own", 503, "<html><h1>503 Service Temporarily Unavailable</h1></html>"],
    ["JSON without a detail", 504, { error: "timeout" }],
  ])("says to look first when a proxy answers for the service with %s", async (_, status, body) => {
    openedAt("leagues.example");
    vi.spyOn(globalThis, "fetch").mockImplementation(proxy(status, body));

    const error = await post(paths.bets, {}).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status, lostAt: NOW, message: `${FIRST} ${AWAY}` });
    expect(heard).toEqual([NOW]);
  });

  it.each([
    ["with an error from the browser", () => Promise.resolve(cutOff())],
    ["without the browser saying so", () => Promise.resolve(answer('{"lines": ['))],
  ])("says to look first when the answer broke off %s", async (_, broken) => {
    openedAt("leagues.example");
    vi.spyOn(globalThis, "fetch").mockImplementation(broken);

    const error = await post(paths.bets, {}).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status: 0, lostAt: NOW, message: `${FIRST} ${ON_SERVER}` });
    expect(heard).toEqual([NOW]);
  });

  it.each([
    ["adding a bet", paths.bets],
    ["matching a bet", paths.link(3)],
    ["matching a leg", paths.leg(3)],
    ["naming a player", paths.player(3)],
    ["settling a bet", paths.settle(3)],
    ["correcting a bet", paths.edit(3)],
    ["removing a bet", paths.remove(3)],
    ["reading closing prices", paths.close],
    ["adding a promotion", paths.promos],
    ["removing a promotion", paths.promoRemove],
    ["reading the promotions' prices", paths.promoPrices],
    ["logging a promotion's bet", paths.promoLog],
    ["logging a same-game parlay", paths.promoSameGameLog],
    ["reading the smart bets' prices", paths.smartBetPrices],
    ["reading another sport's prices", address(paths.smartBetPrices, { sport: "basketball_nba" })],
    ["logging a smart bet", paths.smartBetLog],
    ["running the backtest", paths.backtestRun],
    ["turning notifications on", paths.pushDevices],
    ["turning notifications off", paths.pushRemove],
    ["sending a test", paths.pushTest],
  ])("says to look first after %s", async (_, path) => {
    openedAt("leagues.example");
    const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(nothing);

    await expect(post(path)).rejects.toMatchObject({ lostAt: NOW, message: `${FIRST} ${ON_SERVER}` });
    fetch.mockImplementation(proxy(502, ""));
    await expect(post(path)).rejects.toMatchObject({ lostAt: NOW, message: `${FIRST} ${AWAY}` });
    expect(heard).toEqual([NOW, NOW]);
  });

  it.each([
    ["a page", () => get(paths.bets)],
    ["logging in", () => post(paths.login, { password: "made-up" })],
    ["logging out", () => post(paths.logout)],
    ["whether the service has this device", () => post(paths.pushCheck, { endpoint: "made-up" })],
  ])("still says to try again for %s, which does no harm twice", async (_, ask) => {
    openedAt("leagues.example");
    const fetch = vi.spyOn(globalThis, "fetch");

    for (const lost of [nothing, () => Promise.resolve(cutOff())]) {
      fetch.mockImplementation(lost);
      const message = unreachable("leagues.example", true);
      await expect(ask()).rejects.toMatchObject({ status: 0, lostAt: null, message });
      expect(message).toContain("wait a minute and try again");
    }
    fetch.mockImplementation(proxy(502, ""));
    await expect(ask()).rejects.toMatchObject({
      status: 502,
      lostAt: null,
      message: AWAY.replace("and look", "and try again"),
    });
    expect(heard).toEqual([]);
  });

  it.each([409, 502, 503])("leaves a refusal in the service's own words as it is, with %i", async (status) => {
    openedAt("leagues.example");
    vi.spyOn(globalThis, "fetch").mockImplementation(proxy(status, { detail: "Made-up refusal." }));

    const error = await post(paths.bets, {}).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status, lostAt: null, message: "Made-up refusal." });
    expect(heard).toEqual([]);
  });
});

describe("what to do when the service cannot be reached", () => {
  const START =
    "The service cannot be reached. Start it with `uv run sportstools serve` and try again.";
  const OFFLINE =
    "The service cannot be reached: this device seems to be offline. Connect it and try again.";

  it.each(["localhost", "127.0.0.1", "[::1]"])("starts it on its own computer, at %s", (host) => {
    expect(unreachable(host, true)).toBe(START);
    // It needs no connection there.
    expect(unreachable(host, false)).toBe(START);
  });

  it.each(["192.0.2.10", "[2001:db8::10]", "made-up-pc", "made-up-pc.local"])(
    "checks the network and the other computer on a home network, at %s",
    (host) => {
      expect(unreachable(host, true)).toBe(
        "The service cannot be reached. Check that this device is on the same network as the computer the service runs on, and that the service is running there. If both are so, its certificate may have run out.",
      );
      expect(unreachable(host, false)).toBe(OFFLINE);
    },
  );

  it.each(["leagues.example", "localhost.example", "10.leagues.example"])(
    "checks the connection, then waits, then checks the certificate, at %s",
    (host) => {
      expect(unreachable(host, true)).toBe(
        "The service cannot be reached. Check this device's connection, then wait a minute and try again. If that does not help, check that this device's certificate is installed and has not run out.",
      );
      expect(unreachable(host, false)).toBe(OFFLINE);
    },
  );

  it("never names the address", () => {
    for (const host of ["192.0.2.10", "made-up-pc", "leagues.example"]) {
      expect(unreachable(host, true)).not.toContain(host);
    }
  });
});

describe("post", () => {
  it("sends a POST with the header the service asks for, and no body", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ heading: "Promotions" }));

    await expect(post(paths.promoPrices)).resolves.toEqual({ heading: "Promotions" });

    expect(fetch).toHaveBeenCalledWith("/api/promos/prices", {
      method: "POST",
      headers: { Accept: "application/json", "X-SportsTools": "1" },
    });
  });

  it("sends what it is given as JSON", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ lines: [] }));

    await expect(post(paths.promoSameGameLog, { number: 1 })).resolves.toEqual({ lines: [] });

    expect(fetch).toHaveBeenCalledWith("/api/promos/same-game/log", {
      method: "POST",
      headers: {
        Accept: "application/json",
        "X-SportsTools": "1",
        "Content-Type": "application/json",
      },
      body: '{"number":1}',
    });
  });

  it("gives the service's own words for an error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      answer({ detail: "A backtest is already running." }, 409),
    );

    const error = await post(paths.backtestRun).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, message: "A backtest is already running." });
  });
});

describe("a request without a session", () => {
  let listening = new AbortController();
  afterEach(() => {
    listening.abort();
  });

  /** The texts the app is told to show the login page with, from now to the test's end. */
  function heard(): string[] {
    const texts: string[] = [];
    listening = new AbortController();
    window.addEventListener(
      LOGGED_OUT,
      (event) => {
        if (event instanceof CustomEvent && typeof event.detail === "string") texts.push(event.detail);
      },
      { signal: listening.signal },
    );
    return texts;
  }

  it("tells the app to show the login page, in the service's words", async () => {
    const texts = heard();
    vi.spyOn(globalThis, "fetch").mockImplementation(() =>
      Promise.resolve(answer({ detail: "Log in made-up." }, 401)),
    );

    await expect(get(paths.overview)).rejects.toMatchObject({ status: 401 });
    await expect(post(paths.promoPrices)).rejects.toMatchObject({ status: 401 });

    expect(texts).toEqual(["Log in made-up.", "Log in made-up."]);
  });

  it("leaves a wrong password to the login page", async () => {
    const texts = heard();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "Not the password." }, 401));

    await expect(post(paths.login, { password: "made-up" })).rejects.toMatchObject({
      message: "Not the password.",
    });

    expect(texts).toEqual([]);
  });

  it("is not told for any other refusal", async () => {
    const texts = heard();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "Not from the app." }, 403));

    await expect(post(paths.logout)).rejects.toMatchObject({ status: 403 });

    expect(texts).toEqual([]);
  });
});

describe("address", () => {
  it("sends a list once for each item, in place of any already there", () => {
    expect(address("/api/trade", { give: ["101", "102"], get: ["201"] })).toBe(
      "/api/trade?give=101&give=102&get=201",
    );
    expect(address("/api/trade?give=9", { give: ["101"] })).toBe("/api/trade?give=101");
    expect(address("/api/trade", { give: [] })).toBe("/api/trade");
  });

  it("leaves a path alone when there is nothing to ask", () => {
    expect(address("/api/bets")).toBe("/api/bets");
    expect(address("/api/bets/summary", { year: undefined })).toBe("/api/bets/summary");
  });

  it("adds to a query the path already has", () => {
    expect(address("/api/overview?week=14", { refresh: true })).toBe(
      "/api/overview?week=14&refresh=true",
    );
    expect(address("/api/overview?week=14", { week: 15 })).toBe("/api/overview?week=15");
  });

  it("escapes what it is given", () => {
    expect(address("/api/bets/summary", { year: "20 26&x=1" })).toBe(
      "/api/bets/summary?year=20+26%26x%3D1",
    );
  });
});

describe("paths", () => {
  it("escapes a league's id", () => {
    expect(paths.waivers("a/b")).toBe("/api/leagues/a%2Fb/waivers");
  });
});
