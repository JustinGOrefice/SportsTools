import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { betDetails, betsPage, item } from "./fixtures";
import { SPORTS } from "./forms";
import { links } from "./router";
import { AWAY, bodiesSent, held, open, Refusal, serve } from "./testing";
import type { BetChanged, BetItem, BetsPage, Match } from "./types";

const NFL = "americanfootball_nfl";
const A_BET: Match = { kind: "bet", line: false, player: false, leg: null, legs: null, sport: null };
const A_LEG: Match = { kind: "leg", line: false, player: false, leg: 1, legs: null, sport: NFL };

const SPREAD = "6. KC -6.5 -110 at FanDuel";
const PROP = "5. over (player_pass_yds) -110 at FanDuel";
const PARLAY = "4. Chiefs and Lions (parlay) +264 at FanDuel";
const LOOKED_UP = "3. Dallas Cowboys +3.5 -105 at DraftKings";

function bet(id: number, title: string, match: Match | null): BetItem {
  const placed = item(title, "Sunday's early game. Placed Sun Dec 13.");
  const details = betDetails();
  return { id, version: `v${String(id)}`, open: true, settled: null, item: placed, details, match, name_player: false };
}

/** The log with three bets in your own words, each still to be matched, above the others. */
function log(spread: Match | null = A_BET, parlay: Match | null = A_LEG): BetsPage {
  return {
    ...betsPage,
    heading: "Bet log: 6 bets",
    bets: [
      bet(6, SPREAD, spread),
      bet(5, PROP, { ...A_BET, line: true, player: true }),
      bet(4, PARLAY, parlay),
      ...betsPage.bets,
    ],
  };
}

const matched: BetChanged = {
  lines: [
    item(
      "Matched bet #6 to its game: Kansas City Chiefs -6.5 -110 at FanDuel, $10.00",
      "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
    ),
    item("Press Read closing prices within an hour of kickoff to read its closing price."),
    item("Its earlier row is kept in bets.history.csv, with when it was changed."),
  ],
};

const legMatched: BetChanged = {
  lines: [
    item(
      "Matched leg 1 of 2 of bet #4: Quinn Backer over 250.5 (player_pass_yds)",
      "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
    ),
  ],
};

function card(title: string) {
  const found = screen.getByRole("heading", { name: title }).closest("section");
  if (found === null) throw new Error("each bet has a card");
  return within(found);
}

function type(title: string, label: string, value: string) {
  fireEvent.change(card(title).getByLabelText(label), { target: { value } });
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

async function openLog(answers: Record<string, unknown> = {}) {
  const table: Record<string, unknown> = { "/api/bets": log(), ...answers };
  const asked = serve(table);
  open(links.bets);
  await screen.findByRole("heading", { name: "Bet log: 6 bets" });
  return { asked, table };
}

describe("matching a bet to its game", () => {
  it("is offered under each bet the service says is still to be matched, and no other", async () => {
    await openLog();

    expect(card(SPREAD).getByText("Match to its game")).toBeTruthy();
    // Its heading, above the button that matches the leg.
    expect(card(PARLAY).getByText("Match leg 1", { selector: "summary" })).toBeTruthy();
    expect(card(LOOKED_UP).queryByText("Match to its game")).toBeNull();
    // A bet logged with its line and in a market without a player asks for neither.
    expect(card(SPREAD).queryByLabelText("Line")).toBeNull();
    expect(card(SPREAD).queryByLabelText("Player")).toBeNull();
    expect(card(SPREAD).queryByLabelText("Legs")).toBeNull();
    // A bet has its sport already.
    expect(card(SPREAD).queryByLabelText("Sport")).toBeNull();
  });

  it("looks the game up by team and day, says what the service said and reloads the log", async () => {
    const { asked, table } = await openLog({ "POST /api/bets/6/link": matched });
    fireEvent.click(card(SPREAD).getByText("Match to its game"));
    type(SPREAD, "Team", " chiefs ");
    type(SPREAD, "Day of the game", "2026-12-13");

    table["/api/bets"] = log(null);
    fireEvent.click(card(SPREAD).getByRole("button", { name: "Match bet 6" }));

    const said = await card(SPREAD).findByText(/^Matched bet #6 to its game/);
    expect(said.closest("[role=status]")?.textContent).toContain("Dallas Cowboys at Kansas City Chiefs");
    expect(said.closest("[role=status]")?.textContent).toContain("Its earlier row is kept in");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/6/link", "/api/bets"]);
    // A pick left empty is left out, so the bet keeps its own.
    expect(sent(1)).toEqual({ game: "chiefs", kickoff: "2026-12-13" });
    // Matched, the bet has nothing left to match, and is still there to settle.
    expect(card(SPREAD).queryByText("Match to its game")).toBeNull();
    expect(card(SPREAD).getByRole("button", { name: "Settle bet 6" })).toBeTruthy();
  });

  it("asks a prop for the player and the line it was logged without", async () => {
    await openLog({ "POST /api/bets/5/link": matched });

    type(PROP, "Team", "chiefs");
    type(PROP, "Player", "Quinn Backer");
    type(PROP, "Line", "250.5");
    type(PROP, "Pick", "Over");
    fireEvent.click(card(PROP).getByRole("button", { name: "Match bet 5" }));

    await screen.findByText(/^Matched bet #6/);
    expect(sent(1)).toEqual({ game: "chiefs", pick: "Over", player: "Quinn Backer", point: 250.5 });
  });

  it("matches a parlay's legs one at a time, and asks for its count of legs until it is known", async () => {
    const { asked, table } = await openLog({ "POST /api/bets/4/leg": legMatched });
    expect(card(PARLAY).queryByLabelText("Market name")).toBeNull();

    fireEvent.change(card(PARLAY).getByLabelText("Market"), { target: { value: "prop" } });
    type(PARLAY, "Team", "chiefs");
    type(PARLAY, "Market name", "player_pass_yds");
    type(PARLAY, "Player", "Quinn Backer");
    type(PARLAY, "Pick", "over");
    type(PARLAY, "Line", "250.5");
    type(PARLAY, "Legs", "2");
    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 2 });
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 1" }));

    await card(PARLAY).findByText("Match leg 2 of 2");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/4/leg", "/api/bets"]);
    expect(sent(1)).toEqual({
      game: "chiefs",
      market: "player_pass_yds",
      pick: "over",
      player: "Quinn Backer",
      point: 250.5,
      legs: 2,
    });
    expect(card(PARLAY).getByRole("status").textContent).toContain("Matched leg 1 of 2 of bet #4");
    // The next leg starts empty, in the same market, and the count of legs is known now.
    expect(card(PARLAY).getByLabelText("Team")).toHaveProperty("value", "");
    expect(card(PARLAY).getByLabelText("Market")).toHaveProperty("value", "prop");
    expect(card(PARLAY).queryByLabelText("Legs")).toBeNull();
  });

  it("sends a moneyline leg without a line, player or market name", async () => {
    await openLog({ "POST /api/bets/4/leg": legMatched });

    type(PARLAY, "Team", "chiefs");
    type(PARLAY, "Pick", "chiefs");
    type(PARLAY, "Legs", "2");
    expect(card(PARLAY).queryByLabelText("Line")).toBeNull();
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 1" }));

    await screen.findByText(/^Matched leg 1 of 2/);
    expect(sent(1)).toEqual({ game: "chiefs", market: "h2h", pick: "chiefs", legs: 2 });
  });

  it("sends an alternate spread leg with its line, by its own market", async () => {
    await openLog({ "POST /api/bets/4/leg": legMatched });

    fireEvent.change(card(PARLAY).getByLabelText("Market"), { target: { value: "alternate_spreads" } });
    expect(card(PARLAY).queryByLabelText("Market name")).toBeNull();
    expect(card(PARLAY).queryByLabelText("Player")).toBeNull();
    type(PARLAY, "Team", "chiefs");
    type(PARLAY, "Pick", "chiefs");
    type(PARLAY, "Line", "-10.5");
    type(PARLAY, "Legs", "2");
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 1" }));

    await screen.findByText(/^Matched leg 1 of 2/);
    expect(sent(1)).toEqual({
      game: "chiefs",
      market: "alternate_spreads",
      pick: "chiefs",
      point: -10.5,
      legs: 2,
    });
  });

  it("matches a leg in another sport than the parlay's, and keeps the sport for the next one", async () => {
    const { table } = await openLog({ "POST /api/bets/4/leg": legMatched });
    expect(card(PARLAY).getByLabelText("Sport")).toHaveProperty("value", NFL);

    type(PARLAY, "Sport", "basketball_nba");
    type(PARLAY, "Team", "celtics");
    type(PARLAY, "Pick", "celtics");
    type(PARLAY, "Legs", "3");
    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 3 });
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 1" }));

    await card(PARLAY).findByText("Match leg 2 of 3");
    expect(sent(1)).toEqual({
      game: "celtics",
      market: "h2h",
      pick: "celtics",
      sport: "basketball_nba",
      legs: 3,
    });
    expect(card(PARLAY).getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");

    // Back in the parlay's own sport, the leg names none.
    type(PARLAY, "Sport", NFL);
    type(PARLAY, "Team", "lions");
    type(PARLAY, "Pick", "lions");
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 2" }));

    // The first post, the log again, then this one.
    await waitFor(() => {
      expect(sent(3)).toEqual({ game: "lions", market: "h2h", pick: "lions" });
    });
  });

  it("starts from the parlay's own sport, listed or not", async () => {
    const boxing = "boxing_boxing";
    await openLog({ "/api/bets": log(A_BET, { ...A_LEG, legs: 2, sport: boxing }) });

    const sport = card(PARLAY).getByLabelText("Sport");
    expect(sport).toHaveProperty("value", boxing);
    expect(within(sport).getAllByRole("option").map((each) => each.textContent)).toEqual([
      boxing,
      ...SPORTS.map(([, name]) => name),
    ]);
  });

  it("says why in the service's words when a bet cannot be matched, and keeps what was typed", async () => {
    const why =
      "KC does not pick one side of Dallas Cowboys at Kansas City Chiefs. Fill in Pick with one of the teams.";
    const { asked } = await openLog({ "POST /api/bets/6/link": new Refusal(409, why) });

    type(SPREAD, "Team", "chiefs");
    fireEvent.click(card(SPREAD).getByRole("button", { name: "Match bet 6" }));

    expect((await card(SPREAD).findByRole("alert")).textContent).toBe(why);
    expect(asked).toEqual(["/api/bets", "POST /api/bets/6/link"]);
    expect(card(SPREAD).getByLabelText("Team")).toHaveProperty("value", "chiefs");
    expect(card(SPREAD).getByRole("button", { name: "Match bet 6" })).toHaveProperty("disabled", false);
  });
});

describe("a parlay's leg whose answer was lost", () => {
  const LOST = /^This may have gone through\. Look before you try again\. /;

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  async function wait(seconds: number) {
    await act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
  }

  /** Fill in the first leg and press the button that matches it. */
  function send() {
    type(PARLAY, "Sport", "basketball_nba");
    type(PARLAY, "Market", "spreads");
    type(PARLAY, "Team", "celtics");
    type(PARLAY, "Pick", "celtics");
    type(PARLAY, "Line", "-4.5");
    type(PARLAY, "Legs", "3");
    fireEvent.click(card(PARLAY).getByRole("button", { name: "Match leg 1" }));
  }

  /** The form starts on the second leg as it does after an answer. */
  function expectSecond() {
    expect(card(PARLAY).getByRole("button", { name: "Match leg 2" })).toHaveProperty("disabled", false);
    expect(card(PARLAY).queryByRole("alert")).toBeNull();
    for (const label of ["Team", "Pick", "Line"]) {
      expect(card(PARLAY).getByLabelText(label)).toHaveProperty("value", "");
    }
    expect(card(PARLAY).getByLabelText("Market")).toHaveProperty("value", "spreads");
    expect(card(PARLAY).getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");
  }

  it("leaves nothing under the next leg once the page shows that it was matched", async () => {
    const { table } = await openLog({ "POST /api/bets/4/leg": AWAY });
    send();
    expect((await card(PARLAY).findByRole("alert")).textContent).toMatch(LOST);

    // Until then it is still the first leg's form.
    await wait(5);
    expect(card(PARLAY).getByRole("alert").textContent).toMatch(LOST);
    expect(card(PARLAY).getByLabelText("Team")).toHaveProperty("value", "celtics");

    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 3 });
    await wait(5);
    expectSecond();

    // What is typed for the second leg stays as the page is read on.
    type(PARLAY, "Team", "lakers");
    await wait(5);
    expect(card(PARLAY).getByLabelText("Team")).toHaveProperty("value", "lakers");
  });

  it("takes away what matching the leg before it said", async () => {
    const { table } = await openLog({ "POST /api/bets/4/leg": legMatched });
    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 3 });
    send();
    await screen.findByText(/^Matched leg 1 of 2 of bet #4/);

    table["POST /api/bets/4/leg"] = AWAY;
    fireEvent.click(await card(PARLAY).findByRole("button", { name: "Match leg 2" }));

    expect((await card(PARLAY).findByRole("alert")).textContent).toMatch(LOST);
    expect(screen.queryByText(/^Matched leg 1 of 2 of bet #4/)).toBeNull();
  });

  it("leaves what matching the leg before it said when the service refused this one", async () => {
    const { table } = await openLog({ "POST /api/bets/4/leg": legMatched });
    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 3 });
    send();
    await screen.findByText(/^Matched leg 1 of 2 of bet #4/);

    table["POST /api/bets/4/leg"] = new Refusal(409, "No such game.");
    fireEvent.click(await card(PARLAY).findByRole("button", { name: "Match leg 2" }));

    expect((await card(PARLAY).findByRole("alert")).textContent).toBe("No such game.");
    expect(screen.getByText(/^Matched leg 1 of 2 of bet #4/)).toBeTruthy();
  });

  it("leaves nothing there when the page shows it before the loss is known", async () => {
    const slow = held();
    const { table } = await openLog({ "POST /api/bets/4/leg": slow.answer, "POST /api/bets/6/link": AWAY });
    fireEvent.click(card(SPREAD).getByRole("button", { name: "Match bet 6" }));
    await card(SPREAD).findByRole("alert");
    send();
    table["/api/bets"] = log(A_BET, { ...A_LEG, leg: 2, legs: 3 });
    await wait(5);

    slow.give(AWAY);
    await wait(0.1);

    expectSecond();
  });
});

describe("naming a prop's player", () => {
  const MATCHED_PROP = "7. over 250.5 (player_pass_yds) -115 at FanDuel";
  const named: BetChanged = {
    lines: [
      item("Bet #7 is now on Quinn Backer: Quinn Backer over 250.5 (player_pass_yds) -115 at FanDuel, $5.00"),
      item("Press Read all closing prices within an hour of kickoff to read its closing price."),
      item("Its earlier row is kept in bets.history.csv, with when it was changed."),
    ],
  };

  /** The log with a prop matched to its game without its player, above the others. */
  function withProp(nameIt = true): BetsPage {
    const prop = { ...bet(7, MATCHED_PROP, null), name_player: nameIt };
    return { ...log(), heading: "Bet log: 7 bets", bets: [prop, ...log().bets] };
  }

  async function openProp(answers: Record<string, unknown> = {}) {
    const table: Record<string, unknown> = { "/api/bets": withProp(), ...answers };
    const asked = serve(table);
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 7 bets" });
    return { asked, table };
  }

  it("is offered under each bet the service says needs it, and no other", async () => {
    await openProp();

    expect(card(MATCHED_PROP).getByText("Name its player", { selector: "summary" })).toBeTruthy();
    expect(card(MATCHED_PROP).queryByText("Match to its game")).toBeNull();
    expect(card(PROP).queryByText("Name its player")).toBeNull();
    expect(card(LOOKED_UP).queryByText("Name its player")).toBeNull();
  });

  it("names the player, says what the service said and reloads the log", async () => {
    const { asked, table } = await openProp({ "POST /api/bets/7/player": named });
    fireEvent.click(card(MATCHED_PROP).getByText("Name its player"));
    type(MATCHED_PROP, "Player", " Quinn Backer ");

    table["/api/bets"] = withProp(false);
    fireEvent.click(card(MATCHED_PROP).getByRole("button", { name: "Name the player of bet 7" }));

    const said = await card(MATCHED_PROP).findByText(/^Bet #7 is now on Quinn Backer/);
    expect(said.closest("[role=status]")?.textContent).toContain("Read all closing prices");
    expect(said.closest("[role=status]")?.textContent).toContain("Its earlier row is kept in");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/7/player", "/api/bets"]);
    expect(sent(1)).toEqual({ player: "Quinn Backer" });
    expect(card(MATCHED_PROP).queryByText("Name its player")).toBeNull();
    expect(card(MATCHED_PROP).getByRole("button", { name: "Settle bet 7" })).toBeTruthy();
  });

  it("says why in the service's words when no player is named, and keeps the form", async () => {
    const why = "The bet cannot be saved:\n  The bet needs its player's name.";
    const { asked } = await openProp({ "POST /api/bets/7/player": new Refusal(422, why) });

    fireEvent.click(card(MATCHED_PROP).getByRole("button", { name: "Name the player of bet 7" }));

    expect((await card(MATCHED_PROP).findByRole("alert")).textContent).toContain(
      "The bet needs its player's name.",
    );
    expect(asked).toEqual(["/api/bets", "POST /api/bets/7/player"]);
    // Left empty, the name is left out, so the service says what is missing.
    expect(sent(1)).toEqual({});
  });

  it.each([
    ["takes away", "its answer was lost", AWAY, /^This may have gone through\. /, 0],
    ["leaves", "the service refused", new Refusal(422, "Say who it is on."), /^Say who it is on\.$/, 1],
  ])("%s what an earlier change to the bet said when %s", async (_, _when, answer, why, left) => {
    await openProp({
      "POST /api/bets/7/edit": { lines: [item("Corrected bet #7: over 250.5 (player_pass_yds) -115 at FanDuel, $6.00")] },
      "POST /api/bets/7/player": answer,
    });
    fireEvent.click(card(MATCHED_PROP).getByRole("button", { name: "Correct bet 7" }));
    fireEvent.click(screen.getByRole("button", { name: "Correct it" }));
    await screen.findByText(/^Corrected bet #7/);

    fireEvent.click(card(MATCHED_PROP).getByRole("button", { name: "Name the player of bet 7" }));

    expect((await card(MATCHED_PROP).findByRole("alert")).textContent).toMatch(why);
    expect(screen.queryAllByText(/^Corrected bet #7/)).toHaveLength(left);
  });
});
