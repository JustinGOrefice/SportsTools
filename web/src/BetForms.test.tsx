import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { betsPage, item, noBetsPage } from "./fixtures";
import { links } from "./router";
import { bodiesSent, headersSent, open, Refusal, serve } from "./testing";
import type { BetChanged } from "./types";

const logged: BetChanged = {
  lines: [
    item(
      "Logged bet #4: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
      "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
    ),
    item("Run `sportstools bets close` within an hour of kickoff to read its closing price."),
  ],
};

const settled: BetChanged = {
  lines: [item("Settled bet #3 as won: Dallas Cowboys +3.5 -105 at DraftKings, $10.00", "It won $9.52.")],
};

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

async function openLog(answers: Record<string, unknown> = {}) {
  const asked = serve({ "/api/bets": betsPage, ...answers });
  open(links.bets);
  await screen.findByRole("heading", { name: "Bet log: 3 bets" });
  return asked;
}

describe("adding a bet", () => {
  it("logs a bet on a game looked up by team, says what the service said and reloads the log", async () => {
    const asked = await openLog({ "POST /api/bets": logged });

    type("Team", " chiefs ");
    type("Pick", "cowboys");
    type("Odds", "+180");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    const said = await screen.findByText(/^Logged bet #4: Dallas Cowboys moneyline \+180/);
    expect(said.closest("[role=status]")?.textContent).toContain("Dallas Cowboys at Kansas City Chiefs");
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "/api/bets"]);
    expect(headersSent()[1]).toEqual({
      Accept: "application/json",
      "X-SportsTools": "1",
      "Content-Type": "application/json",
    });
    // A box left empty is left out, so the service's default holds.
    expect(sent(1)).toEqual({
      book: "fanduel",
      sport: "americanfootball_nfl",
      game: "chiefs",
      market: "h2h",
      pick: "cowboys",
      odds: 180,
      stake: 10,
      bonus_bet: false,
      note: "",
    });
    // The form is ready for the next bet.
    expect(screen.getByLabelText("Team")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "");
  });

  it("logs a parlay in your own words with when it kicks off and was placed", async () => {
    await openLog({ "POST /api/bets": logged });

    fireEvent.change(screen.getByLabelText("Book"), { target: { value: "draftkings" } });
    fireEvent.click(screen.getByLabelText("In my own words"));
    expect(screen.queryByLabelText("Team")).toBeNull();
    type("Game", "Three-leg parlay");
    type("Day of the game", "2026-12-13");
    type("Kickoff time", "16:25");
    fireEvent.change(screen.getByLabelText("Market"), { target: { value: "parlay" } });
    expect(screen.queryByLabelText("Line")).toBeNull();
    type("Legs", "3");
    type("Pick", "Three legs");
    type("Odds", "595");
    type("Stake", "5");
    fireEvent.click(screen.getByLabelText("The stake was a bonus bet"));
    type("Day placed", "2026-12-09");
    type("Time placed", "20:15");
    type("Note", "Made up");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByRole("status");
    expect(sent(1)).toEqual({
      book: "draftkings",
      sport: "americanfootball_nfl",
      event: "Three-leg parlay",
      kickoff: "2026-12-13T16:25",
      market: "parlay",
      pick: "Three legs",
      legs: 3,
      odds: 595,
      stake: 5,
      bonus_bet: true,
      placed: "2026-12-09T20:15",
      note: "Made up",
    });
    // The next bet keeps the book and the way its game is named.
    expect(screen.getByLabelText("Book")).toHaveProperty("value", "draftkings");
    expect(screen.getByLabelText("Game")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Kickoff time")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Time placed")).toHaveProperty("value", "");
  });

  it("looks a game up in the sport chosen, and keeps the sport for the next bet", async () => {
    await openLog({ "POST /api/bets": logged });
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "americanfootball_nfl");

    fireEvent.change(screen.getByLabelText("Sport"), {
      target: { value: "americanfootball_ncaaf" },
    });
    type("Team", "hawks");
    type("Pick", "hawks");
    type("Odds", "-120");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByRole("status");
    expect(sent(1)).toMatchObject({ sport: "americanfootball_ncaaf", game: "hawks" });
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "americanfootball_ncaaf");
    expect(screen.getByLabelText("Team")).toHaveProperty("value", "");
  });

  it("sends a day alone as it is, and a time alone as typed for the service to answer", async () => {
    await openLog({ "POST /api/bets": logged });

    type("Team", "chiefs");
    type("Day of the game", "2026-12-13");
    type("Pick", "cowboys");
    type("Odds", "+180");
    type("Stake", "10");
    type("Time placed", "20:15");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByRole("status");
    expect(sent(1)).toMatchObject({ kickoff: "2026-12-13", placed: "20:15" });
  });

  it("asks for each day and time in a box of its own, as a phone's pickers need", async () => {
    await openLog();
    // Chrome on some Android phones closes in the picker of a box for a day and a time
    // together. A box for each opens the phone's own date and time pickers instead.
    const together = () => document.querySelectorAll('input[type="datetime-local"]');
    expect(screen.getByLabelText("Day placed")).toHaveProperty("type", "date");
    expect(screen.getByLabelText("Time placed")).toHaveProperty("type", "time");
    expect(together()).toHaveLength(0);
    fireEvent.click(screen.getByLabelText("In my own words"));
    expect(screen.getByLabelText("Kickoff time")).toHaveProperty("type", "time");
    expect(together()).toHaveLength(0);
  });

  it("logs a player prop with its market, player, line and boost", async () => {
    await openLog({ "POST /api/bets": logged });

    type("Team", "chiefs");
    fireEvent.change(screen.getByLabelText("Market"), { target: { value: "other" } });
    type("Market name", "player_pass_yds");
    type("Player", "Made-up Passer");
    type("Pick", "over");
    type("Line", "249.5");
    type("Odds", "-115");
    type("Stake", "5");
    type("Profit boost, in percent", "50");
    type("Boost cap, in dollars", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByRole("status");
    expect(sent(1)).toEqual({
      book: "fanduel",
      sport: "americanfootball_nfl",
      game: "chiefs",
      market: "player_pass_yds",
      pick: "over",
      player: "Made-up Passer",
      point: 249.5,
      odds: -115,
      stake: 5,
      boost: 50,
      boost_cap: 10,
      bonus_bet: false,
      note: "",
    });
  });

  it("logs an alternate total by its own market, with its line and no player", async () => {
    await openLog({ "POST /api/bets": logged });

    type("Team", "chiefs");
    fireEvent.change(screen.getByLabelText("Market"), { target: { value: "alternate_totals" } });
    expect(screen.queryByLabelText("Market name")).toBeNull();
    expect(screen.queryByLabelText("Player")).toBeNull();
    type("Pick", "over");
    type("Line", "52.5");
    type("Odds", "+250");
    type("Stake", "5");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByRole("status");
    expect(sent(1)).toEqual({
      book: "fanduel",
      sport: "americanfootball_nfl",
      game: "chiefs",
      market: "alternate_totals",
      pick: "over",
      point: 52.5,
      odds: 250,
      stake: 5,
      bonus_bet: false,
      note: "",
    });
  });

  it("sends a figure that is not a number as typed, and shows why the service refused it", async () => {
    const asked = await openLog({
      "POST /api/bets": new Refusal(
        422,
        "The bet cannot be saved:\n  The odds are a number, such as -110 or +150.",
      ),
    });

    type("Team", "chiefs");
    type("Pick", "cowboys");
    type("Odds", "plus 180");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/The odds are a number/);
    expect((sent(1) as { odds: unknown }).odds).toBe("plus 180");
    // Nothing was logged, so the log is not read again, and what was typed stays.
    expect(asked).toEqual(["/api/bets", "POST /api/bets"]);
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "plus 180");
    expect(screen.getByRole("button", { name: "Log this bet" })).toHaveProperty("disabled", false);
  });

  it("gives its examples in each field's hint, not as a placeholder that would read as a value", async () => {
    await openLog();

    const odds = screen.getByRole("textbox", { name: "Odds", description: /such as -110 or \+150\.$/ });
    expect(odds.getAttribute("placeholder")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Team", description: /such as chiefs\.$/ })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Stake", description: "In dollars." })).toBeTruthy();
    expect(document.querySelectorAll(".bet-form [placeholder]")).toHaveLength(0);
  });

  it("is there before the log is, to add the first bet", async () => {
    serve({ "/api/bets": noBetsPage });

    open(links.bets);

    await screen.findByText(/^There is no bet log at bets\.csv yet\./);
    expect(screen.getByText("Add a bet")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Log this bet" })).toBeTruthy();
  });
});

describe("settling a bet", () => {
  function card(title: string): HTMLElement {
    const heading = screen.getByRole("heading", { name: title });
    const found = heading.closest("section");
    if (found === null) throw new Error("each bet has a card");
    return found;
  }

  it("is offered on the open bets only", async () => {
    await openLog();

    expect(screen.getByRole("button", { name: "Settle bet 3" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Settle bet 2" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Settle bet 1" })).toBeNull();
    expect(within(card("3. Dallas Cowboys +3.5 -105 at DraftKings")).getByLabelText("Result")).toBeTruthy();
  });

  it("records the result, says what the service said in the bet's place and reloads the log", async () => {
    const asked = await openLog({ "POST /api/bets/3/settle": settled });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect(await screen.findByText("Settled bet #3 as won: Dallas Cowboys +3.5 -105 at DraftKings, $10.00")).toBeTruthy();
    expect(screen.getByText("It won $9.52.")).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "POST /api/bets/3/settle", "/api/bets"]);
    expect(sent(1)).toEqual({ result: "won" });
    // The form goes once the bet is settled, so it cannot be settled twice.
    expect(screen.queryByRole("button", { name: "Settle bet 3" })).toBeNull();
  });

  it("keeps a result picked under a bet with that bet when a new bet goes in above it", async () => {
    const answers: Record<string, unknown> = { "/api/bets": betsPage, "POST /api/bets": logged };
    serve(answers);
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });
    const third = "3. Dallas Cowboys +3.5 -105 at DraftKings";
    fireEvent.change(within(card(third)).getByLabelText("Result"), { target: { value: "lost" } });

    // The log read again after the add has the new bet first, newest first.
    const fourth = "4. Kansas City Chiefs moneyline -150 at FanDuel";
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 4 bets",
      bets: [
        {
          id: 4,
          version: "v4",
          open: true,
          item: item(fourth, "Placed Sat Dec 19. Stake $10.00. Open."),
          match: null,
          name_player: false,
        },
        ...betsPage.bets,
      ],
    };
    type("Team", "chiefs");
    type("Pick", "chiefs");
    type("Odds", "-150");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    await screen.findByRole("heading", { name: "Bet log: 4 bets" });

    expect(within(card(third)).getByLabelText("Result")).toHaveProperty("value", "lost");
    expect(within(card(fourth)).getByLabelText("Result")).toHaveProperty("value", "won");
  });

  it("keeps a result picked under a bet with that bet when the Open filter is turned on", async () => {
    const first = "1. Green Bay Packers moneyline +130 at FanDuel";
    serve({
      "/api/bets": {
        ...betsPage,
        bets: betsPage.bets.map((bet) => (bet.id === 1 ? { ...bet, open: true } : bet)),
      },
    });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });
    fireEvent.change(within(card(first)).getByLabelText("Result"), { target: { value: "push" } });

    // Bet 2 has settled, so the filter moves bet 1 up from third place to second.
    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(within(card(first)).getByLabelText("Result")).toHaveProperty("value", "push");
    expect(
      within(card("3. Dallas Cowboys +3.5 -105 at DraftKings")).getByLabelText("Result"),
    ).toHaveProperty("value", "won");
  });

  it("asks a cash-out for what the book paid back", async () => {
    await openLog({ "POST /api/bets/3/settle": settled });
    const bet = within(card("3. Dallas Cowboys +3.5 -105 at DraftKings"));
    expect(bet.queryByLabelText("Paid back")).toBeNull();

    fireEvent.change(bet.getByLabelText("Result"), { target: { value: "cash_out" } });
    fireEvent.change(bet.getByLabelText("Paid back"), { target: { value: "12.50" } });
    fireEvent.click(bet.getByRole("button", { name: "Settle bet 3" }));

    await screen.findByText("It won $9.52.");
    expect(sent(1)).toEqual({ result: "cash_out", payout: 12.5 });
  });

  it("says why in the service's words when a bet cannot be settled, and keeps the form", async () => {
    await openLog({
      "POST /api/bets/3/settle": new Refusal(
        409,
        "Bet #3 has settled already, as lost. To change it, run `sportstools bets settle 3 RESULT`, " +
          "with RESULT one of won, lost, push, void or cash_out.",
      ),
    });

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Bet #3 has settled already, as lost. To change it, run sportstools bets settle 3 RESULT, " +
        "with RESULT one of won, lost, push, void or cash_out.",
    );
    expect(alert.querySelector("code")?.textContent).toBe("sportstools bets settle 3 RESULT");
    expect(screen.getByRole("button", { name: "Settle bet 3" })).toHaveProperty("disabled", false);
  });
});
