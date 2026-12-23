import { afterEach, describe, expect, it, vi } from "vitest";

import { address, ApiError, get, LOGGED_OUT, paths, post } from "./api";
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
    ["not JSON", "Bad Gateway"],
    ["JSON without a detail", { error: "x" }],
    ["a detail that is not text", { detail: [{ msg: "x" }] }],
    ["JSON that is not an object", null],
  ])("falls back to the status for an error that is %s", async (_, body) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer(body, 502));

    await expect(get(paths.overview)).rejects.toThrow("The service answered with an error (HTTP 502).");
  });

  it("says how to start the service when it cannot be reached", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    const error = await get(paths.settings).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status: 0 });
    expect((error as ApiError).message).toContain("uv run sportstools serve");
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

  it("says how to start the service when it cannot be reached", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(post(paths.smartBetPrices)).rejects.toMatchObject({ status: 0 });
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
