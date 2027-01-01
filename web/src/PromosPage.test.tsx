import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  item,
  promosRead,
  promosUnread,
  sameGameLogged,
  sameGameShort,
  sameGameWorth,
} from "./fixtures";
import { CHANGED } from "./PromosPage";
import { links } from "./router";
import { AWAY, bodiesSent, headersSent, held, open, Refusal, serve } from "./testing";
import type { PromosPage, SameGamePair } from "./types";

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

  it("says above the bets that the log could not be read, and nothing when it was", async () => {
    const unread = "Your bet log could not be read, so no bet on this page is looked for in it.";
    const answers: Record<string, unknown> = {
      "/api/promos": { ...promosRead, log_unread: unread },
      "POST /api/promos/prices": promosRead,
    };
    serve(answers);
    open(links.promos);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(unread);
    const first = screen.getByRole("heading", { name: /^Sunday boost: FanDuel 50% profit boost/ });
    expect(alert.compareDocumentPosition(first)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    // The bets stay on the page, each with its form.
    expect(screen.getByRole("button", { name: /^Log this bet: Dallas Cowboys/ })).toBeTruthy();

    answers["/api/promos"] = promosRead;
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  it("lists no price check before prices are read", async () => {
    serve({ "/api/promos": promosUnread });

    open(links.promos);

    await screen.findByRole("heading", { name: "Promotions" });
    expect(screen.queryByRole("button", { name: "Check price" })).toBeNull();
  });

  it("checks the price typed for a same-game parlay, reading no prices, and shows how to log it", async () => {
    const check =
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game";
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
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game";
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
      games: ["first-game"],
      odds: 290,
      stake: 5,
    });
  });

  it("says that a parlay is in the log when the page is opened, and still checks its price", async () => {
    const logged = "This bet is in your log, as bet #4.";
    serve({
      "/api/promos": { ...promosRead, same_game: promosRead.same_game.map((pair) => ({ ...pair, logged })) },
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game":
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
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game":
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
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game":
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
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B150&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game":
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
      "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B50&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game":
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
    "/api/promos/same-game?promotion=Two-leg+boost&number=1&price=%2B300&pair=Kansas+City+Chiefs+-6.5+%2B+Under+47.5&games=first-game";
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

  const PRICES = "POST /api/promos/prices";
  const PAIR = "Kansas City Chiefs -6.5 + Under 47.5";
  const LOST = /^This may have gone through\. Look before you try again\. /;

  async function wait(seconds: number) {
    await act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
  }

  /** The page with new prices, which change what a price for the parlay is worth. */
  function newPrices(changes: Partial<SameGamePair> = {}): PromosPage {
    return {
      ...promosRead,
      prices: { ...promosRead.prices, lines: ["Prices read just now."] },
      same_game: promosRead.same_game.map((pair) => ({ ...pair, version: "new", ...changes })),
    };
  }

  /** Send the form that logs the parlay, with odds and a stake typed, and lose the answer. */
  async function loseLog() {
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+290" } });
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);
  }

  /** The check is gone, with its button and its form, and what was typed to check is not. */
  function expectCleared() {
    expect(screen.getByText("Prices read just now.")).toBeTruthy();
    expect(screen.queryByText("Worth taking at this price.")).toBeNull();
    expect(screen.queryByText("If you place it, log it with:")).toBeNull();
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(screen.getByText(CHANGED)).toBeTruthy();
    expect(screen.getByLabelText(PRICE_BOX)).toHaveProperty("value", "+300");
  }

  it("clears the check once the button brought new prices, as it was made against others", async () => {
    await check({ [PRICES]: newPrices() });

    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await wait(0.1);

    expectCleared();
  });

  it("clears it when they come as the page is read again, and not when their answer is lost", async () => {
    const answers: Record<string, unknown> = { [PRICES]: AWAY };
    await check(answers);
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await wait(6);
    // The service is still reading them: the page shows the prices that the check was made against.
    expect(screen.getByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Log it" })).toBeTruthy();

    answers["/api/promos"] = newPrices();
    await wait(5);

    expectCleared();
  });

  it("clears one made after that loss too", async () => {
    const answers: Record<string, unknown> = { "/api/promos": promosRead, [PRICES]: AWAY, [CHECK]: sameGameWorth };
    serve(answers);
    open(links.promos);
    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));
    await wait(6);
    fireEvent.change(screen.getByLabelText(PRICE_BOX), { target: { value: "+300" } });
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    expect(await screen.findByRole("button", { name: LOG_BUTTON })).toBeTruthy();

    answers["/api/promos"] = newPrices();
    await wait(5);

    expectCleared();
  });

  it("keeps the check, and the form with what was typed, when the prices read are the same", async () => {
    await check({ [PRICES]: promosRead });
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+290" } });

    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await wait(0.1);

    expect(screen.getByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+290");
    expect(screen.queryByText(CHANGED)).toBeNull();
  });

  it("reads the page again when the check was made against newer prices than it shows", async () => {
    const newer = { ...sameGameWorth, version: "new" };
    const answers: Record<string, unknown> = { "/api/promos": promosRead, [CHECK]: newer };
    const asked = serve(answers);
    open(links.promos);
    fireEvent.change(await screen.findByLabelText(PRICE_BOX), { target: { value: "+300" } });
    const slow = held();
    answers["/api/promos"] = slow.answer;

    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    // The check is the newer of the two, so it shows while the page catches up with it.
    expect(await screen.findByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.queryByText(CHANGED)).toBeNull();
    expect(asked).toEqual(["/api/promos", CHECK, "/api/promos"]);
    slow.give(newPrices());
    await wait(0.1);

    expect(screen.getByText("Prices read just now.")).toBeTruthy();
    expect(screen.getByText("Worth taking at this price.")).toBeTruthy();
    expect(screen.queryByText(CHANGED)).toBeNull();
  });

  it("keeps a form whose answer was lost when new prices clear its check", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();

    // They rank the parlay second now, so it has another number.
    const other: SameGamePair = {
      section: 2,
      promotion: "Two-leg boost",
      number: 1,
      pair: "Dallas Cowboys +6.5 + Over 47.5",
      games: ["other-game"],
      version: "other",
      logged: null,
    };
    const second = newPrices({ number: 2 });
    answers["/api/promos"] = { ...second, same_game: [other, ...second.same_game] };
    await wait(5);

    expect(screen.queryByText("Worth taking at this price.")).toBeNull();
    expect(screen.queryByText("If you place it, log it with:")).toBeNull();
    expect(screen.getByText(CHANGED)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(LOST);
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+290");
    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "5");
    const box = `Price the app offers for 2. ${PAIR}`;
    expect(screen.getByLabelText(box)).toHaveProperty("value", "+300");

    // Closed, it cannot be opened again from the old check.
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
    // Nor does its message come back once the parlay is no longer listed.
    answers["/api/promos"] = { ...second, same_game: [other] };
    await wait(5);
    expect(screen.queryByLabelText(box)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says that the parlay is in the log, and no more, once it is and new prices came", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();

    answers["/api/promos"] = newPrices({ logged: IN_LOG });
    await wait(5);

    expect(screen.getByText(IN_LOG)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(CHANGED)).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
  });

  it("keeps the message on the page when new prices no longer list the parlay", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();

    answers["/api/promos"] = newPrices({ pair: "Kansas City Chiefs -7 + Under 47.5" });
    await wait(5);

    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    const kept = screen.getByRole("alert");
    expect(kept.textContent).toMatch(new RegExp(`^${PAIR.replaceAll("+", "\\+")}: This may have gone through`));
    expect(kept.textContent).toMatch(/This page no longer lists the bet, so look for it on the Bets page\.$/);
    expect(kept.querySelector("a")?.getAttribute("href")).toBe(links.bets);

    // Listed again and in the log, it is no longer in doubt, whatever is listed after.
    answers["/api/promos"] = newPrices({ logged: IN_LOG });
    await wait(5);
    expect(screen.queryByRole("alert")).toBeNull();
    answers["/api/promos"] = { ...newPrices(), same_game: [] };
    await wait(5);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  /** What the form said, at the top of the page now that the form is gone. */
  const KEPT = new RegExp(
    `^${PAIR.replaceAll("+", "\\+")}: This may have gone through\\..* Look for it on the Bets page\\.$`,
  );
  const kept = () => screen.queryAllByRole("alert").filter((each) => KEPT.test(each.textContent));

  it("keeps the message on the page when the price is checked again after new prices", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();
    answers["/api/promos"] = newPrices();
    answers[CHECK] = { ...sameGameWorth, version: "new" };
    await wait(5);
    // Its own form says it until then, and it is said once.
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(kept()).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));

    expect(kept()).toHaveLength(1);
    // The new form was not sent, so closing it settles nothing.
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(kept()).toHaveLength(1);

    // Sent and lost as well, the new form says so itself. Logged, nothing is in doubt.
    fireEvent.click(screen.getByRole("button", { name: LOG_BUTTON }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toMatch(LOST);
    });
    answers[LOG] = sameGameLogged;
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  it("keeps it when that check is lost too", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();

    answers["/api/promos"] = AWAY;
    answers[CHECK] = AWAY;
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    await wait(1);

    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(kept()).toHaveLength(1);
  });

  it("keeps what is said of a loss that is known once the price was checked again", async () => {
    const slow = held();
    await check({ [LOG]: slow.answer });
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    expect(await screen.findByRole("button", { name: LOG_BUTTON })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();

    slow.give(AWAY);
    await wait(0.1);

    expect(kept()).toHaveLength(1);
  });

  it("has nothing in doubt once a check says that the parlay is in the log", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await check(answers);
    await loseLog();

    // The page is not read again meanwhile, so only the check says it.
    answers["/api/promos"] = AWAY;
    answers[CHECK] = { ...sameGameWorth, log: null, logged: IN_LOG };
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));

    expect(await screen.findByText(IN_LOG)).toBeTruthy();
    expect(screen.queryByText(/This may have gone through/)).toBeNull();
  });

  it("says that a parlay is in the log when the answer comes after the price was checked again", async () => {
    const slow = held();
    const answers: Record<string, unknown> = { [LOG]: slow.answer };
    const asked = await check(answers);
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    expect(await screen.findByRole("button", { name: LOG_BUTTON })).toBeTruthy();

    answers["/api/promos"] = aMinuteLater(IN_LOG);
    slow.give(sameGameLogged);

    expect(await screen.findByText(IN_LOG)).toBeTruthy();
    expect(screen.queryByRole("button", { name: LOG_BUTTON })).toBeNull();
    expect(asked).toEqual(["/api/promos", CHECK, LOG, CHECK, "/api/promos"]);
  });

  it("says what was logged when the page cannot be read again, though a later form is lost", async () => {
    const first = held();
    const second = held();
    const answers: Record<string, unknown> = { [LOG]: first.answer };
    await check(answers);
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    fireEvent.click(screen.getByRole("button", { name: "Check price" }));
    answers[LOG] = second.answer;
    fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    answers["/api/promos"] = AWAY;
    first.give(sameGameLogged);
    await wait(0.1);
    const late = () =>
      screen.queryAllByRole("status").filter((each) => /^Logged bet #4/.test(each.textContent));
    expect(late()).toHaveLength(1);
    second.give(AWAY);
    await wait(0.1);

    // The second form says that its own answer was lost. The bet is known to be logged all the same.
    expect(screen.getByRole("alert").textContent).toMatch(LOST);
    expect(late()).toHaveLength(1);
    // Closing it takes back what it said, and not that the bet was logged.
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(late()).toHaveLength(1);
    answers["/api/promos"] = { ...newPrices(), same_game: [] };
    await wait(5);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(late()).toHaveLength(1);

    answers["/api/promos"] = newPrices({ logged: IN_LOG });
    await wait(5);
    expect(screen.getByText(IN_LOG)).toBeTruthy();
    expect(late()).toHaveLength(0);
  });

  describe("with two parlays of one name, as when two teams meet twice", () => {
    /** The two as the page lists them, and whether each is in the log. */
    function pairs(first: string | null, second: string | null): [SameGamePair, SameGamePair] {
      const [pair] = promosRead.same_game;
      if (pair === undefined) throw new Error("the page lists no parlay");
      const other = { ...pair, number: 2, games: ["second-game"], version: "two", logged: second };
      return [{ ...pair, logged: first }, other];
    }

    /** The page with both. */
    function both(first: string | null, second: string | null): PromosPage {
      return { ...promosRead, same_game: pairs(first, second) };
    }

    /** The address that checks the price of the one on this game. */
    function checkOf(number: number, game: string) {
      return CHECK.replace("number=1", `number=${String(number)}`).replace("first-game", game);
    }

    /** Check the second's price, send its form and lose the answer. */
    async function loseSecond(page: PromosPage) {
      const answers: Record<string, unknown> = {
        "/api/promos": page,
        [checkOf(2, "second-game")]: { ...sameGameWorth, version: "two" },
        [LOG]: AWAY,
      };
      serve(answers);
      open(links.promos);
      const box = await screen.findByLabelText(`Price the app offers for 2. ${PAIR}`);
      fireEvent.change(box, { target: { value: "+300" } });
      checkSecond();
      fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
      await loseLog();
      return answers;
    }

    function checkSecond() {
      const button = screen.getAllByRole("button", { name: "Check price" })[1];
      if (button === undefined) throw new Error("the second parlay has no form");
      fireEvent.click(button);
    }

    it("keeps the form and its message with the one sent", async () => {
      const warned = vi.spyOn(console, "error");
      await loseSecond(both(null, null));

      await wait(10);

      expect(screen.getByRole("alert").textContent).toMatch(LOST);
      const form = screen.getByRole("button", { name: "Log it" }).closest(".price-check");
      expect(form?.textContent).toContain(`2. ${PAIR}`);
      expect(warned).not.toHaveBeenCalled();
    });

    it("keeps what was said of the second though the first is in the log", async () => {
      const answers = await loseSecond(both(IN_LOG, null));

      checkSecond();
      expect(await screen.findByRole("button", { name: LOG_BUTTON })).toBeTruthy();
      expect(kept()).toHaveLength(1);

      const SECOND = "This bet is in your log, as bet #9.";
      answers["/api/promos"] = both(null, SECOND);
      await wait(5);
      expect(screen.getByText(SECOND)).toBeTruthy();
      expect(kept()).toHaveLength(0);
    });

    /** Check the price of the one on this game, and open its form with odds and a stake typed. */
    async function openOn(number: number, game: string, version: string) {
      const answers: Record<string, unknown> = {
        "/api/promos": both(null, null),
        [checkOf(number, game)]: { ...sameGameWorth, version },
        [LOG]: sameGameLogged,
      };
      const asked = serve(answers);
      open(links.promos);
      const box = await screen.findByLabelText(boxOf(number));
      fireEvent.change(box, { target: { value: "+300" } });
      fireEvent.submit(box);
      fireEvent.click(await screen.findByRole("button", { name: LOG_BUTTON }));
      fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+290" } });
      fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "5" } });
      return { answers, asked };
    }

    const boxOf = (number: number) => `Price the app offers for ${String(number)}. ${PAIR}`;

    /** Have the page read prices that list these parlays. */
    async function read(answers: Record<string, unknown>, same_game: SameGamePair[]) {
      answers[PRICES] = { ...promosRead, same_game, heading: "Read since" };
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      await screen.findByRole("heading", { name: "Read since" });
    }

    it("keeps an open form with its own game when new prices rank them the other way", async () => {
      const { answers, asked } = await openOn(1, "first-game", "5a6b7c8d9e0f1a2b");
      const [first, second] = pairs(null, null);

      await read(answers, [{ ...second, number: 1 }, { ...first, number: 2 }]);

      expect(screen.getByLabelText(boxOf(1))).toHaveProperty("value", "");
      expect(screen.getByLabelText(boxOf(2))).toHaveProperty("value", "+300");
      const button = screen.getByRole("button", { name: "Log it" });
      expect(button.closest(".price-check")?.textContent).toContain(`2. ${PAIR}`);
      fireEvent.click(button);
      await screen.findByText(/^Logged bet #4/);
      expect(JSON.parse(bodiesSent()[asked.indexOf(LOG)] as string)).toEqual({
        promotion: "Two-leg boost",
        number: 2,
        pair: PAIR,
        games: ["first-game"],
        odds: 290,
        stake: 5,
      });
    });

    it("closes the form of a game that begins, and leaves the other's parlay as it was", async () => {
      const { answers } = await openOn(1, "first-game", "5a6b7c8d9e0f1a2b");
      answers[LOG] = AWAY;
      await loseLog();
      const [, second] = pairs(null, null);

      await read(answers, [{ ...second, number: 1 }]);

      expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
      expect(screen.queryByText(CHANGED)).toBeNull();
      expect(screen.getByLabelText(boxOf(1))).toHaveProperty("value", "");
      // What was said of the first's bet is at the top, and the page no longer lists that one.
      expect(screen.getByRole("alert").textContent).toMatch(/This page no longer lists the bet, so look/);
      // Nor is it known to be in the log because the other is.
      await read(answers, [{ ...second, number: 1, logged: IN_LOG }]);
      expect(await screen.findByText(IN_LOG)).toBeTruthy();
      expect(screen.getByRole("alert")).toBeTruthy();
    });

    it("keeps the other's form open when the first game begins", async () => {
      const { answers, asked } = await openOn(2, "second-game", "two");
      const [, second] = pairs(null, null);

      await read(answers, [{ ...second, number: 1 }]);

      expect(screen.getByLabelText(boxOf(1))).toHaveProperty("value", "+300");
      expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+290");
      expect(screen.getByLabelText("Stake")).toHaveProperty("value", "5");
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByText(/^Logged bet #4/);
      expect(JSON.parse(bodiesSent()[asked.indexOf(LOG)] as string)).toMatchObject({
        number: 1,
        games: ["second-game"],
      });
    });

    it("closes the form of an SGP+ when its other leg is on another game", async () => {
      const { answers } = await openOn(1, "first-game", "5a6b7c8d9e0f1a2b");
      const [first] = pairs(null, null);

      await read(answers, [{ ...first, games: ["first-game", "third-game"] }]);

      expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
      expect(screen.getByLabelText(boxOf(1))).toHaveProperty("value", "");
    });
  });
});

describe("a promotion taken out while prices are read", () => {
  const PRICES = "POST /api/promos/prices";
  const REMOVED = "Removed from the promotions file:";
  /** The page without its last promotion. */
  const without: PromosPage = {
    ...promosRead,
    promotions: promosRead.promotions.slice(0, 2),
    entered: promosRead.entered.slice(0, 2),
    same_game: [],
  };

  /** Press Read prices, and take the promotion out before the answer comes. */
  async function removeMeanwhile(answers: Record<string, unknown>) {
    const prices = held();
    answers["/api/promos"] = promosRead;
    answers[PRICES] = prices.answer;
    answers["POST /api/promos/remove"] = { lines: [item(REMOVED, "Two-leg boost")] };
    const asked = serve(answers);
    open(links.promos);
    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Two-leg boost" }));
    return { asked, prices };
  }

  const listed = () => screen.queryByRole("heading", { name: /^Two-leg boost/ }) !== null;

  it("stays out when the prices, worked out with it, come after the page was read again", async () => {
    const answers: Record<string, unknown> = {};
    const { asked, prices } = await removeMeanwhile(answers);
    answers["/api/promos"] = without;
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));
    await screen.findByText(REMOVED);
    await waitFor(() => {
      expect(listed()).toBe(false);
    });

    prices.give(promosRead);

    await screen.findByRole("button", { name: "Read prices again" });
    await waitFor(() => {
      expect(asked.filter((each) => each === "/api/promos")).toHaveLength(3);
      expect(listed()).toBe(false);
    });
  });

  it("stays out when they come while the page is being read again", async () => {
    const answers: Record<string, unknown> = {};
    const { asked, prices } = await removeMeanwhile(answers);
    const slow = held();
    answers["/api/promos"] = slow.answer;
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));
    await screen.findByText(REMOVED);

    answers["/api/promos"] = without;
    prices.give(promosRead);
    await screen.findByRole("button", { name: "Read prices again" });
    slow.give(without);

    await waitFor(() => {
      expect(asked.filter((each) => each === "/api/promos")).toHaveLength(3);
      expect(listed()).toBe(false);
    });
  });
});
