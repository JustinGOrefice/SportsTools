import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { notice, smartBetsBasketball, smartBetsRead, smartBetsUnread } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, follow, headersSent, held, open, Refusal, serve } from "./testing";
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

/** The page with a second bet on the list, at the odds and the stake given. */
function withSecondBet(
  page: SmartBetsPage,
  odds: string,
  stake: string,
  says: string[] = [],
): SmartBetsPage {
  const [card] = page.bets;
  const [form] = page.to_log;
  if (card === undefined || form === undefined) throw new Error("the page lists no bet");
  const second = { ...form, bet: "Over 47.5 at FanDuel", version: "second", odds, stake, logged: null };
  return {
    ...page,
    bets: [card, { ...card, text: `2. Over 47.5 ${odds} at FanDuel` }],
    to_log: [form, { ...second, says: [...form.says, ...says] }],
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

afterEach(() => {
  vi.useRealTimers();
});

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
    expect(screen.getByText(/^1 price at FanDuel, DraftKings and BetMGM beats the fair price/)).toBeTruthy();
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
    expect(screen.getByText(/^The chance of a push, .* has been measured for the NFL only/)).toBeTruthy();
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

  it("keeps what another open form started from when the list is read again", async () => {
    const answers: Record<string, unknown> = {
      "/api/smart-bets": withSecondBet(smartBetsRead, "+110", "4.73"),
      [LOG]: LOGGED,
    };
    const asked = serve(answers);
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
    fireEvent.click(screen.getByRole("button", { name: "Log this bet: Over 47.5 at FanDuel" }));
    const first = within(screen.getByRole("form", { name: /^Log Dallas Cowboys/ }));
    const second = within(screen.getByRole("form", { name: "Log Over 47.5 at FanDuel" }));

    // The list read next has another price and no stake for the second bet, placed by then.
    const gone = "The list gives no stake in dollars for this bet.";
    answers["/api/smart-bets"] = withSecondBet(withBetLogged(), "+125", "", [gone]);
    fireEvent.click(first.getByRole("button", { name: "Log it" }));

    expect(await screen.findByRole("heading", { name: "2. Over 47.5 +125 at FanDuel" })).toBeTruthy();
    expect(second.getByLabelText<HTMLInputElement>("Odds").value).toBe("+110");
    expect(second.getByLabelText<HTMLInputElement>("Stake").value).toBe("4.73");
    expect(second.queryByText(gone)).toBeNull();
    fireEvent.click(second.getByRole("button", { name: "Log it" }));
    await waitFor(() => {
      expect(asked.filter((address) => address === LOG)).toHaveLength(2);
    });
    expect(JSON.parse(String(bodiesSent()[3]))).toMatchObject({ odds: 110, stake: 4.73 });
  });

  it("starts from the newest odds and stake once a form is closed and opened again", async () => {
    const answers: Record<string, unknown> = {
      "/api/smart-bets": withSecondBet(smartBetsRead, "+110", "4.73"),
      [READ_NFL]: withSecondBet(smartBetsRead, "+125", "5.10"),
    };
    serve(answers);
    open(links.smartBets());
    const name = "Log this bet: Over 47.5 at FanDuel";
    fireEvent.click(await screen.findByRole("button", { name }));
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    expect(await screen.findByRole("heading", { name: "2. Over 47.5 +125 at FanDuel" })).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Odds").value).toBe("+110");

    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("button", { name }));

    expect(screen.getByLabelText<HTMLInputElement>("Odds").value).toBe("+125");
    expect(screen.getByLabelText<HTMLInputElement>("Stake").value).toBe("5.10");
  });

  it.each([
    ["before", ["/api/smart-bets", READ_NFL]],
    ["after", [READ_NFL, "/api/smart-bets"]],
  ])(
    "keeps the stakes that count the bet when prices worked out without it come %s",
    async (_, [first = "", second = ""]) => {
      const before = withSecondBet(smartBetsRead, "+105", "20.00");
      const after = withSecondBet(withBetLogged(), "+105", "13.80");
      const give = serveWhenTold();
      open(links.smartBets());
      await give("/api/smart-bets", before);
      fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await give(LOG, LOGGED);

      // The page is read once more after the two of them, whichever came first.
      const bodies: Record<string, unknown> = { [READ_NFL]: before, "/api/smart-bets": after };
      await give(first, bodies[first]);
      await give(second, bodies[second]);
      await give("/api/smart-bets", after);

      fireEvent.click(screen.getByRole("button", { name: /^Log this bet: Over 47\.5/ }));
      expect(screen.getByLabelText("Stake")).toHaveProperty("value", "13.80");
    },
  );

  it("keeps what a lost form said once its bet is no longer listed, until it is in the log", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers: Record<string, unknown> = { "/api/smart-bets": smartBetsRead, [LOG]: AWAY };
    serve(answers);
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await screen.findByRole("alert");

    // Its game began, so the list ends without it.
    answers["/api/smart-bets"] = { ...smartBetsRead, bets: [], to_log: [] };
    await act(() => vi.advanceTimersByTimeAsync(5000));

    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(screen.getByRole("alert").textContent).toMatch(
      /^Dallas Cowboys \+3\.5 at DraftKings .*: This may have gone through\..* look for it on the Bets page\.$/,
    );

    answers["/api/smart-bets"] = withBetLogged();
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText(IN_THE_LOG)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says what was logged when its answer comes once the bet is no longer listed", async () => {
    const slow = held();
    const begun = { ...smartBetsRead, bets: [], to_log: [] };
    const answers: Record<string, unknown> = {
      "/api/smart-bets": smartBetsRead,
      [LOG]: slow.answer,
      [READ_NFL]: begun,
    };
    const asked = serve(answers);
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    // Its game begins meanwhile, so the list ends without it.
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Logging…" })).toBeNull();
    });
    expect(screen.queryByRole("status")).toBeNull();

    answers["/api/smart-bets"] = begun;
    slow.give(LOGGED);

    const said = await screen.findByRole("status");
    expect(said.textContent).toContain("Logged bet 7: Dallas Cowboys +3.5");
    expect(said.textContent).toContain("It is matched to its game.");
    // The list is read again once, as after any bet logged here.
    await waitFor(() => {
      expect(asked).toEqual(["/api/smart-bets", LOG, READ_NFL, "/api/smart-bets"]);
    });
    expect(screen.getByRole("status")).toBeTruthy();

    answers[READ_NFL] = withBetLogged();
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    expect(await screen.findByText(IN_THE_LOG)).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it.each([
    ["says what was logged", LOGGED, /^Logged bet 7/, 0],
    ["says only that it is in the log once the answer is lost", AWAY, IN_THE_LOG, 1],
  ])("%s when a read has the bet in the log before the form has its answer", async (_, answer, said, lines) => {
    const slow = held();
    const answers: Record<string, unknown> = {
      "/api/smart-bets": smartBetsRead,
      [LOG]: slow.answer,
      [READ_NFL]: { ...withBetLogged(), heading: "Read since" },
    };
    serve(answers);
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await screen.findByRole("heading", { name: "Read since" });
    expect(screen.getByRole("button", { name: "Logging…" })).toBeTruthy();

    answers["/api/smart-bets"] = withBetLogged();
    slow.give(answer);

    expect(await screen.findByText(said)).toBeTruthy();
    expect(screen.queryAllByText(IN_THE_LOG)).toHaveLength(lines);
    expect(screen.queryByRole("button", { name: /^Log/ })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says the stakes are out of date when the list cannot be read again, until it is", async () => {
    const answers: Record<string, unknown> = {
      "/api/smart-bets": withSecondBet(smartBetsRead, "+110", "4.73"),
      [LOG]: LOGGED,
      [READ_NFL]: withSecondBet(withBetLogged(), "+110", ""),
    };
    serve(answers);
    open(links.smartBets());
    fireEvent.click(await screen.findByRole("button", { name: OPEN_FORM }));

    answers["/api/smart-bets"] = new Refusal(502, "The service did not answer.");
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    // Under the bet just logged, where the owner is looking.
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "The stakes on this page were worked out before this bet was logged. " +
        "The service did not answer. Load the page again before you place another.",
    );
    expect(alert.closest("section")?.textContent).toContain(BET_HEADING);
    expect(screen.getByRole("status").textContent).toContain("Logged bet 7");
    fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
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
