import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { promosRead, promosUnread, sameGameLogged, sameGameShort, sameGameWorth } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, headersSent, open, Refusal, serve } from "./testing";

/** The box for the price the app offers for the first same-game parlay listed. */
const PRICE_BOX = "Price the app offers for 1. Kansas City Chiefs -6.5 + Under 47.5";
/** The button that opens the form to log it, under a price worth taking. */
const LOG_BUTTON = "Log this bet: Kansas City Chiefs -6.5 + Under 47.5";

describe("the promotions page", () => {
  it("opens without reading a price", async () => {
    const asked = serve({ "/api/promos": promosUnread, "POST /api/promos/prices": promosRead });

    open(links.promos);

    expect(await screen.findByRole("heading", { name: "Promotions" })).toBeTruthy();
    expect(screen.getByText("No prices have been read yet.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /^Sunday boost: FanDuel 50% profit boost/ })).toBeTruthy();
    expect(screen.getByText("Limits: odds of -200 or longer")).toBeTruthy();
    expect(screen.getByText(/Each promotion's own terms apply/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Promotions" }).getAttribute("aria-current")).toBe("page");
    // Only a press of the button reads prices: opening the page spends nothing.
    expect(asked).toEqual(["/api/promos"]);
    expect(asked.some((request) => request.startsWith("POST"))).toBe(false);
  });

  it("reads prices when the button is pressed, and shows what they allow", async () => {
    const asked = serve({ "/api/promos": promosUnread, "POST /api/promos/prices": promosRead });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices (20 credits)" }));

    expect(screen.getByRole("button", { name: "Reading prices…" })).toHaveProperty("disabled", true);
    expect(
      await screen.findByRole("heading", { name: "Promotions at Thu Dec 17, 7:00 AM EST" }),
    ).toBeTruthy();
    expect(asked).toEqual(["/api/promos", "POST /api/promos/prices"]);
    expect(headersSent()[1]).toEqual({ Accept: "application/json", "X-SportsTools": "1" });
    expect(screen.getByText("Prices read 2 min ago.")).toBeTruthy();
    expect(screen.getByText("Dallas Cowboys moneyline +150 at FanDuel")).toBeTruthy();
    expect(screen.getByText("Fair chance 41.2% from 6 books. Price seen 2 min ago.")).toBeTruthy();
    expect(screen.getByText("Expected value: $4.10")).toBeTruthy();
    expect(screen.getByText("No hedge is worked out for a parlay.")).toBeTruthy();
    expect(screen.getByText("1 promotion has expired and is left out.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read prices again" })).toHaveProperty("disabled", false);
  });

  it("lists no price check before prices are read", async () => {
    serve({ "/api/promos": promosUnread });

    open(links.promos);

    await screen.findByRole("heading", { name: "Promotions" });
    expect(screen.queryByRole("button", { name: "Check price" })).toBeNull();
  });

  it("checks the price typed for a same-game parlay, reading no prices, and shows how to log it", async () => {
    const check =
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5";
    const asked = serve({ "/api/promos": promosRead, [check]: sameGameWorth });
    open(links.promos);

    const box = await screen.findByLabelText(PRICE_BOX);
    const button = screen.getByRole("button", { name: "Check price" });
    // Nothing typed, nothing to check.
    expect(button).toHaveProperty("disabled", true);
    fireEvent.change(box, { target: { value: " +300 " } });
    fireEvent.click(button);

    expect(await screen.findByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.getByText("Stake: $6.67, with the 50% boost")).toBeTruthy();
    expect(screen.getByText("If you place it, log it with:")).toBeTruthy();
    expect(screen.getByText(/^uv run sportstools bets add --book fanduel/)).toBeTruthy();
    // A check is a read of the page's own prices: no POST, so no credits.
    expect(asked).toEqual(["/api/promos", check]);
  });

  it("logs a price worth taking from the same form as a play, once, and says what was logged", async () => {
    const check =
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5";
    const asked = serve({
      "/api/promos": promosRead,
      [check]: sameGameWorth,
      "POST /api/promos/same-game/log": sameGameLogged,
    });
    open(links.promos);
    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: " +300 " } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    // The price is edited after the check: the form starts from the price checked.
    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+400" } });

    fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+300");
    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "6.67");
    expect(screen.getByText(/it places no bet and reaches no sportsbook\./)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+290" } });
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect(await screen.findByText(/^Logged bet #4: Kansas City Chiefs -6.5 \+ Under 47.5/)).toBeTruthy();
    expect(screen.getByText(/^It will not get a closing price/)).toBeTruthy();
    // The form goes once the bet is logged, so it cannot be logged twice.
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(asked).toEqual(["/api/promos", check, "POST /api/promos/same-game/log"]);
    expect(headersSent()[2]).toEqual({
      Accept: "application/json",
      "X-SportsTools": "1",
      "Content-Type": "application/json",
    });
    expect(JSON.parse(bodiesSent()[2] as string)).toEqual({
      promotion: "Two-leg boost",
      number: 1,
      pair: "Kansas City Chiefs -6.5 + Under 47.5",
      odds: 290,
      stake: 5,
    });
  });

  it("says that a parlay is in the log when the page is opened, and still checks its price", async () => {
    const logged = "This bet is in your log, as bet #4.";
    serve({
      "/api/promos": { ...promosRead, same_game: promosRead.same_game.map((pair) => ({ ...pair, logged })) },
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5":
        { ...sameGameWorth, log: null, logged },
    });
    open(links.promos);

    expect(await screen.findByText(logged)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(PRICE_BOX), { target: { value: "+300" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));

    expect(await screen.findByText("Worth taking at this price.")).toBeTruthy();
    // It is said once, with nothing left to log.
    expect(screen.getAllByText(logged)).toHaveLength(1);
    expect(screen.queryByText("If you place it, log it with:")).toBeNull();
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
  });

  it("offers the form again for a parlay taken out of the log since the page was opened", async () => {
    const logged = "This bet is in your log, as bet #4.";
    serve({
      "/api/promos": { ...promosRead, same_game: promosRead.same_game.map((pair) => ({ ...pair, logged })) },
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5":
        sameGameWorth,
    });
    open(links.promos);

    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+300" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));

    expect(await screen.findByRole("button", { name: LOG_BUTTON })).toBeTruthy();
    expect(screen.queryByText(logged)).toBeNull();
  });

  it("says why in the service's words when a bet cannot be logged, and keeps the form", async () => {
    serve({
      "/api/promos": promosRead,
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5":
        sameGameWorth,
      "POST /api/promos/same-game/log": new Refusal(
        409,
        "The same-game parlays listed have changed since the page was loaded. Load the page again and check the price against the new list.",
      ),
    });
    open(links.promos);
    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+300" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));

    fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/^The same-game parlays listed have changed/);
    expect(screen.getByRole("button", { name: "Log it" })).toHaveProperty("disabled", false);
  });

  it("shows no command for a price that is not worth taking", async () => {
    serve({
      "/api/promos": promosRead,
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B150&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5":
        sameGameShort,
    });
    open(links.promos);

    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+150" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));

    expect(await screen.findByText(/^Not worth taking/)).toBeTruthy();
    expect(screen.queryByText("If you place it, log it with:")).toBeNull();
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
  });

  it("says why in the service's words when a price cannot be checked", async () => {
    serve({
      "/api/promos": promosRead,
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B50&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5":
        new Refusal(422, "'+50' is not American odds, such as +250 or -120."),
    });
    open(links.promos);

    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+50" } });
    fireEvent.submit(screen.getByLabelText(PRICE_BOX));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "'+50' is not American odds, such as +250 or -120.",
    );
    expect(screen.getByText("Dallas Cowboys moneyline +150 at FanDuel")).toBeTruthy();
  });

  it("keeps the page and says why when a read fails", async () => {
    const asked = serve({
      "/api/promos": promosRead,
      "POST /api/promos/prices": new Refusal(429, "This month's credits at The Odds API are spent."),
    });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "This month's credits at The Odds API are spent.",
    );
    expect(screen.getByText("Dallas Cowboys moneyline +150 at FanDuel")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read prices again" })).toHaveProperty("disabled", false);
    expect(asked).toEqual(["/api/promos", "POST /api/promos/prices"]);
  });

  it("clears the last failure when the next read works", async () => {
    const answers: Record<string, unknown> = {
      "/api/promos": promosUnread,
      "POST /api/promos/prices": new Refusal(502, "The Odds API could not be reached."),
    };
    serve(answers);
    open(links.promos);
    fireEvent.click(await screen.findByRole("button", { name: "Read prices (20 credits)" }));
    await screen.findByRole("alert");

    answers["POST /api/promos/prices"] = promosRead;
    fireEvent.click(screen.getByRole("button", { name: "Read prices (20 credits)" }));

    expect(await screen.findByText("Prices read 2 min ago.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no read when the service says none can be made", async () => {
    const asked = serve({
      "/api/promos": {
        ...promosUnread,
        prices: { read: false, lines: ["No key for The Odds API is set."], can_read: false, credits: 0, per_game: 0 },
      },
    });

    open(links.promos);

    expect(await screen.findByText("No key for The Odds API is set.")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Read prices" });
    expect(button).toHaveProperty("disabled", true);
    fireEvent.click(button);
    expect(asked).toEqual(["/api/promos"]);
  });

  it("shows the service's own words when there is no promotions file", async () => {
    serve({ "/api/promos": new Refusal(404, "There is no promotions file at promos.toml.") });

    open(links.promos);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "There is no promotions file at promos.toml.",
    );
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("a checked price, when the page is read again", () => {
  const CHECK =
    "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5";
  const LOG = "POST /api/promos/same-game/log";
  const IN_LOG = "This bet is in your log, as bet #4.";

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** The page a minute on, whose heading has the time, with what it says of the parlay. */
  function aMinuteLater(logged: string | null) {
    return {
      ...promosRead,
      heading: "Promotions at Thu Dec 17, 7:01 AM EST",
      same_game: promosRead.same_game.map((pair) => ({ ...pair, logged })),
    };
  }

  /** Check a price, and open the form that logs it. */
  async function check(answers: Record<string, unknown>) {
    answers["/api/promos"] = promosRead;
    answers[CHECK] = sameGameWorth;
    const asked = serve(answers);
    open(links.promos);
    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+300" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
    return asked;
  }

  it("keeps the form, its message and what was typed when logging it was lost", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+290" } });
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/^This may have gone through\./);

    answers["/api/promos"] = aMinuteLater(null);
    await act(() => vi.advanceTimersByTimeAsync(5000));

    expect(screen.getByRole("heading", { name: "Promotions at Thu Dec 17, 7:01 AM EST" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/^This may have gone through\./);
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+290");
    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "5");
    expect(screen.getByLabelText(PRICE_BOX)).toHaveProperty("value", "+300");
  });

  it("says that the parlay is in the log once the page does, though the check came before", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    const asked = await check(answers);
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await screen.findByRole("alert");

    answers["/api/promos"] = aMinuteLater(IN_LOG);
    await act(() => vi.advanceTimersByTimeAsync(5000));

    expect(screen.getByText(IN_LOG)).toBeTruthy();
    expect(screen.getByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.queryByText("If you place it, log it with:")).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(asked.filter((each) => each === LOG)).toHaveLength(1);
  });

  it.each([
    ["were read", promosRead],
    ["may have been read, the answer being lost", AWAY],
  ])("clears the check once new prices %s, as it was made against the last ones", async (_, answer) => {
    await check({ "POST /api/promos/prices": answer });

    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await act(() => vi.advanceTimersByTimeAsync(100));

    expect(screen.getByRole("button", { name: "Read prices again" })).toHaveProperty("disabled", false);
    expect(screen.queryByText("Worth taking at this price.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(screen.getByLabelText(PRICE_BOX)).toHaveProperty("value", "");
  });
});
