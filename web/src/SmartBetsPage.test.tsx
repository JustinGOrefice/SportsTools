import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { notice, smartBetsBasketball, smartBetsRead, smartBetsUnread } from "./fixtures";
import { links } from "./router";
import { bodiesSent, follow, headersSent, open, Refusal, serve } from "./testing";
import type { BetChanged, SmartBetsPage } from "./types";

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";
const NBA = "basketball_nba";
const NBA_PAGE = `/api/smart-bets?sport=${NBA}`;
const READ_NFL = "POST /api/smart-bets/prices?sport=americanfootball_nfl";
const READ_NBA = `POST /api/smart-bets/prices?sport=${NBA}`;
const LOG = "POST /api/smart-bets/log";
/** The button that opens the form under the one bet of `smartBetsRead`. */
const OPEN_FORM = /^Log this bet: Dallas Cowboys \+3\.5 at DraftKings \(Kansas City Chiefs at/;
const BET_HEADING = "1. Dallas Cowboys +3.5 -105 at DraftKings";

/** What the service answers once the bet is logged. */
const LOGGED: BetChanged = {
  lines: [
    {
      text: "Logged bet 7: Dallas Cowboys +3.5 -105 at DraftKings, $6.20.",
      items: [{ text: "It is matched to its game.", items: [] }],
    },
  ],
};
const IN_THE_LOG = "This bet is in your log already, as number 7.";

/** The page with its one bet in the log, as the service gives it from then on. */
function withBetLogged(): SmartBetsPage {
  return {
    ...smartBetsRead,
    to_log: smartBetsRead.to_log.map((bet) => ({ ...bet, logged: IN_THE_LOG })),
  };
}

/** The sport picker, which has its label for a screen reader. */
async function picker(): Promise<HTMLSelectElement> {
  return screen.findByRole<HTMLSelectElement>("combobox", { name: "Sport" });
}

/** A service that answers each address when the test says so, in the order it says. */
function serveWhenTold(): (address: string, body: unknown) => Promise<void> {
  const waiting = new Map<string, (answer: Response) => void>();
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const address = typeof input === "string" ? input : "";
    if (address === "/api/notice") return Promise.resolve(new Response(JSON.stringify(notice)));
    return new Promise((resolve) => {
      waiting.set(init?.method === "POST" ? `POST ${address}` : address, resolve);
    });
  });
  return async (address, body) => {
    await waitFor(() => {
      expect(waiting.has(address)).toBe(true);
    });
    await act(async () => {
      waiting.get(address)?.(new Response(JSON.stringify(body)));
      await Promise.resolve();
    });
  };
}

describe("the smart bets page", () => {
  it("opens without reading a price, and with the line on betting within your means", async () => {
    const asked = serve({ "/api/smart-bets": smartBetsUnread, [READ_NFL]: smartBetsRead });

    open(links.smartBets());

    expect(await screen.findByRole("heading", { name: "Smart bets" })).toBeTruthy();
    expect(screen.getByText("No prices have been read yet.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Smart bets" }).getAttribute("aria-current")).toBe("page");
    // Only a press of the button reads prices: opening the page spends nothing.
    expect(asked).toEqual(["/api/smart-bets"]);
  });

  it("reads prices when the button is pressed, and lists the bets in the service's words", async () => {
    const asked = serve({ "/api/smart-bets": smartBetsUnread, [READ_NFL]: smartBetsRead });
    open(links.smartBets());

    fireEvent.click(await screen.findByRole("button", { name: "Read prices (1 credit)" }));

    expect(
      await screen.findByRole("heading", { name: "Smart bets for the NFL at Thu Dec 17, 7:00 AM EST" }),
    ).toBeTruthy();
    expect(asked).toEqual(["/api/smart-bets", READ_NFL]);
    expect(headersSent()[0]).toEqual({ Accept: "application/json" });
    expect(headersSent()[1]).toEqual({ Accept: "application/json", "X-SportsTools": "1" });
    expect(screen.getByText(/^1 price at FanDuel and DraftKings beats the fair price/)).toBeTruthy();
    expect(screen.getByText(/^Stakes are 25% of the Kelly amount/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: BET_HEADING })).toBeTruthy();
    expect(screen.getByText("Estimated edge: 5.2%, or $5.20 for each $100 staked.")).toBeTruthy();
    expect(screen.getByText("Stake: $6.20, which is 25% of the Kelly amount.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("keeps the list and says why when a read fails", async () => {
    serve({
      "/api/smart-bets": smartBetsRead,
      [READ_NFL]: new Refusal(502, "The Odds API could not be reached."),
    });
    open(links.smartBets());

    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));

    expect((await screen.findByRole("alert")).textContent).toBe("The Odds API could not be reached.");
    expect(screen.getByRole("heading", { name: BET_HEADING })).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    serve({ "/api/smart-bets": new Refusal(403, "The betting pages are off on this address.") });

    open(links.smartBets());

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The betting pages are off on this address.",
    );
    // No sport was asked for, so there is no other to go back to.
    expect(screen.queryByRole("link", { name: "Back to Smart bets" })).toBeNull();
  });
});

describe("the sport on the smart bets page", () => {
  it("offers the sports the service names, with the one shown chosen", async () => {
    serve({ "/api/smart-bets": smartBetsUnread });

    open(links.smartBets());

    const choice = await picker();
    expect(choice.value).toBe("americanfootball_nfl");
    expect([...choice.options].map((option) => option.textContent)).toEqual([
      "NFL",
      "NBA",
      "College basketball",
    ]);
  });

  it("shows the sport chosen, with what its own read costs, and reads no price for it", async () => {
    const asked = serve({ "/api/smart-bets": smartBetsUnread, [NBA_PAGE]: smartBetsBasketball });
    open(links.smartBets());

    fireEvent.change(await picker(), { target: { value: NBA } });

    expect(
      await screen.findByRole("heading", { name: "Smart bets for the NBA at Thu Dec 17, 7:00 AM EST" }),
    ).toBeTruthy();
    expect((await picker()).value).toBe(NBA);
    expect(screen.getByText("A new read costs 3 credits of The Odds API.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read prices (3 credits)" })).toBeTruthy();
    expect(screen.getByText(/^The chance of a push has been measured for the NFL only/)).toBeTruthy();
    expect(asked).toEqual(["/api/smart-bets", NBA_PAGE]);
    // The address holds the choice, so a reload of the page stays on it.
    expect(window.location.hash).toBe(`#/smart-bets?sport=${NBA}`);
  });

  it("opens on the sport in the address, as a reload does, and reads that sport's prices", async () => {
    const asked = serve({
      [NBA_PAGE]: smartBetsBasketball,
      [READ_NBA]: { ...smartBetsBasketball, summary: ["No price beats the fair price by 1%."] },
    });
    open(links.smartBets(NBA));

    fireEvent.click(await screen.findByRole("button", { name: "Read prices (3 credits)" }));

    expect(await screen.findByText("No price beats the fair price by 1%.")).toBeTruthy();
    expect(asked).toEqual([NBA_PAGE, READ_NBA]);
  });

  it("offers the way back when the service does not read the sport in the address", async () => {
    const refused = "The Smart bets page does not read that sport.";
    serve({
      "/api/smart-bets": smartBetsUnread,
      "/api/smart-bets?sport=curling": new Refusal(404, refused),
    });
    open(links.smartBets("curling"));
    expect((await screen.findByRole("alert")).textContent).toBe(refused);

    const back = screen.getByRole("link", { name: "Back to Smart bets" });
    expect(back.getAttribute("href")).toBe("#/smart-bets");
    follow("#/smart-bets");

    expect(await screen.findByRole("heading", { name: "Smart bets" })).toBeTruthy();
  });

  it("never shows one sport's bets for another when the answers come out of order", async () => {
    const answer = serveWhenTold();
    open(links.smartBets());
    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledWith("/api/smart-bets", expect.anything());
    });
    follow(links.smartBets(NBA));

    await answer(NBA_PAGE, smartBetsBasketball);
    await answer("/api/smart-bets", smartBetsRead);

    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(smartBetsBasketball.heading);
    expect((await picker()).value).toBe(NBA);
    expect(screen.queryByRole("heading", { name: BET_HEADING })).toBeNull();
  });

  it("drops a read of one sport's prices that ends once another sport is shown", async () => {
    const answer = serveWhenTold();
    open(links.smartBets());
    await answer("/api/smart-bets", smartBetsUnread);
    fireEvent.click(screen.getByRole("button", { name: "Read prices (1 credit)" }));
    follow(links.smartBets(NBA));
    await answer(NBA_PAGE, smartBetsBasketball);

    // The NBA's button is its own: the NFL's read, still on its way, does not hold it.
    expect(screen.getByRole("button", { name: "Read prices (3 credits)" })).toHaveProperty(
      "disabled",
      false,
    );
    await answer(READ_NFL, smartBetsRead);

    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(smartBetsBasketball.heading);
    expect(screen.queryByRole("heading", { name: BET_HEADING })).toBeNull();
  });
});

describe("logging a smart bet", () => {
  it("starts from the odds and stake listed, and sends what the boxes hold with the sport", async () => {
    const answers: Record<string, unknown> = { "/api/smart-bets": smartBetsRead, [LOG]: LOGGED };
    const asked = serve(answers);
    open(links.smartBets());

    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));

    expect(screen.getByText(/^Place the bet yourself in the sportsbook's app first\./)).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Odds").value).toBe("-105");
    const stake = screen.getByLabelText<HTMLInputElement>("Stake");
    expect(stake.value).toBe("6.20");
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "-108" } });
    fireEvent.change(stake, { target: { value: "5" } });
    answers["/api/smart-bets"] = withBetLogged();
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("status")).textContent).toContain("Logged bet 7");
    expect(JSON.parse(String(bodiesSent()[1]))).toEqual({
      sport: "americanfootball_nfl",
      version: "0a1b2c3d4e5f6071",
      odds: -108,
      stake: 5,
    });
    // The list is read again, since the bet takes its share of the other stakes. No price is.
    await waitFor(() => {
      expect(asked).toEqual(["/api/smart-bets", LOG, "/api/smart-bets"]);
    });
    // What was logged stays, and there is no button left to log it twice.
    expect(screen.getByRole("status").textContent).toContain("It is matched to its game.");
    expect(screen.queryByText(IN_THE_LOG)).toBeNull();
    expect(screen.queryByRole("button", { name: OPEN_FORM })).toBeNull();
  });

  it("says a bet is in the log already in place of the button", async () => {
    serve({ "/api/smart-bets": withBetLogged() });

    open(links.smartBets());

    expect(await screen.findByText(IN_THE_LOG)).toBeTruthy();
    expect(screen.queryByRole("button", { name: OPEN_FORM })).toBeNull();
  });

  it("leaves the stake empty when the list gives none, and sends none until one is typed", async () => {
    const unstaked = {
      ...smartBetsRead,
      to_log: smartBetsRead.to_log.map((bet) => ({ ...bet, stake: "" })),
    };
    serve({
      "/api/smart-bets": unstaked,
      [LOG]: new Refusal(422, "Say what you staked, in dollars."),
    });
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));

    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Say what you staked, in dollars.");
    expect(JSON.parse(String(bodiesSent()[1]))).toMatchObject({ odds: -105, stake: null });
  });

  it("keeps the form, with what was typed, when the bet is no longer listed", async () => {
    const changed = "That bet is no longer on the list. Load the page again to see what is.";
    const asked = serve({ "/api/smart-bets": smartBetsRead, [LOG]: new Refusal(409, changed) });
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "4" } });

    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("alert")).textContent).toBe(changed);
    expect(screen.getByLabelText<HTMLInputElement>("Stake").value).toBe("4");
    expect(asked).toEqual(["/api/smart-bets", LOG]);
  });
});
