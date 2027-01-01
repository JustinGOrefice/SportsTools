import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { item, promosRead, promosUnread } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, headersSent, open, Refusal, serve } from "./testing";
import type { PromoChanged } from "./types";

const added: PromoChanged = {
  lines: [
    item("Added to the promotions file:"),
    item("Sunday bonus: FanDuel bonus bet of $25.00", "Expires Sun Dec 20, 7:00 PM EST"),
  ],
};

const removed: PromoChanged = {
  lines: [
    item("Removed from the promotions file:"),
    item(
      "Sunday boost: FanDuel 50% profit boost, stake up to $25.00",
      "Expires Sun Dec 20, 1:00 PM EST",
    ),
  ],
};

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function pick(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

async function openPage(answers: Record<string, unknown> = {}) {
  const asked = serve({ "/api/promos": promosUnread, ...answers });
  open(links.promos);
  await screen.findByRole("heading", { name: "Promotions" });
  fireEvent.click(screen.getByText("Add a promotion"));
  return asked;
}

function add() {
  fireEvent.click(screen.getByRole("button", { name: "Add this promotion" }));
}

describe("adding a promotion", () => {
  it("adds a bonus bet, says what the service said and reloads the page without reading prices", async () => {
    const asked = await openPage({ "POST /api/promos": added });

    type("Name", " Sunday bonus ");
    type("Amount, in dollars", "25");
    type("Day it expires", "2026-12-20");
    type("Time it expires", "19:00");
    type("Terms", "One bet.");
    add();

    const said = await screen.findByText("Added to the promotions file:");
    expect(said.closest("[role=status]")?.textContent).toContain("Expires Sun Dec 20, 7:00 PM EST");
    expect(asked).toEqual(["/api/promos", "POST /api/promos", "/api/promos"]);
    expect(headersSent()[1]).toEqual({
      Accept: "application/json",
      "X-SportsTools": "1",
      "Content-Type": "application/json",
    });
    // A box left empty is left out, so the file's default holds.
    expect(sent(1)).toEqual({
      name: "Sunday bonus",
      book: "fanduel",
      kind: "bonus_bet",
      amount: 25,
      expires: "2026-12-20T19:00",
      terms: "One bet.",
    });
    // The form is ready for the next one.
    expect(screen.getByLabelText("Name")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Amount, in dollars")).toHaveProperty("value", "");
  });

  it("offers no promotion at a book whose prices are not read", async () => {
    await openPage({ "POST /api/promos": added });
    const books = screen.getByLabelText<HTMLSelectElement>("Book").options;
    expect([...books].map((option) => option.value)).toEqual(["fanduel", "draftkings", "betmgm"]);
  });

  it("adds a promotion at BetMGM", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Book", "betmgm");
    type("Name", "Sunday bonus");
    type("Amount, in dollars", "25");

    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({ name: "Sunday bonus", book: "betmgm", kind: "bonus_bet", amount: 25 });
  });

  it("keeps the book and the kind for the next promotion", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Book", "draftkings");
    pick("Kind", "no_sweat");
    type("Name", "Second chance");
    type("Stake up to, in dollars", "50");

    add();
    await screen.findByText("Added to the promotions file:");

    expect(screen.getByLabelText("Book")).toHaveProperty("value", "draftkings");
    expect(screen.getByLabelText("Kind")).toHaveProperty("value", "no_sweat");
    expect(screen.getByLabelText("Stake up to, in dollars")).toHaveProperty("value", "");
  });

  it("sends a profit boost's limits, its prop markets and the parlays it takes", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "profit_boost");
    type("Name", "Chiefs boost");
    type("Boost, in percent", "30");
    type("Stake up to, in dollars", "50");
    type("Extra winnings up to, in dollars", "100");
    fireEvent.click(screen.getByLabelText("It also takes a parlay"));
    pick("Parlays it takes", "same_game");
    fireEvent.click(screen.getByLabelText("Spread"));
    type("Prop markets", "player_pass_yds, player_rush_yds,");
    type("Teams", "Chiefs, Bills");
    type("First day of games", "2026-12-19");
    type("Last day of games", "2026-12-21");
    type("Last kickoff time", "20:15");
    type("Shortest odds", "-200");
    type("Longest odds", "+500");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Chiefs boost",
      book: "fanduel",
      kind: "profit_boost",
      boost: 30,
      max_stake: 50,
      max_extra: 100,
      parlays: true,
      parlay_type: "same_game",
      markets: ["h2h", "totals", "player_pass_yds", "player_rush_yds"],
      games: ["Chiefs", "Bills"],
      kickoff_from: "2026-12-19",
      kickoff_to: "2026-12-21T20:15",
      min_odds: -200,
      max_odds: 500,
    });
  });

  it("sends a futures bet's competition and outcomes, with no games to kick off", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "profit_boost");
    type("Name", "Futures boost");
    type("Boost, in percent", "25");
    type("Stake up to, in dollars", "10");
    fireEvent.click(screen.getByLabelText("It also takes a parlay"));
    fireEvent.click(screen.getByLabelText("A futures bet"));

    expect(screen.queryByLabelText("It also takes a parlay")).toBeNull();
    expect(screen.queryByLabelText("First day of games")).toBeNull();
    expect(screen.queryByLabelText("Sport")).toBeNull();
    type("Competition", "americanfootball_nfl_super_bowl_winner");
    type("Outcomes", "Chiefs");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Futures boost",
      book: "fanduel",
      kind: "profit_boost",
      boost: 25,
      max_stake: 10,
      sport: "americanfootball_nfl_super_bowl_winner",
      markets: ["outrights"],
      games: ["Chiefs"],
    });
  });

  it("offers a futures bet only for the kinds that can be used on one", async () => {
    await openPage();

    for (const kind of ["bonus_bet", "profit_boost", "no_sweat"]) {
      pick("Kind", kind);
      expect(screen.getByLabelText("A futures bet")).toBeTruthy();
    }
    for (const kind of [
      "deposit_match",
      "bet_and_get",
      "parlay_boost",
      "parlay_insurance",
      "boosted_price",
      "early_win",
      "king_of_the_court",
    ]) {
      pick("Kind", kind);
      expect(screen.queryByLabelText("A futures bet")).toBeNull();
    }
  });

  it("sends an Early Win's lead and stake, for the NBA unless another sport is picked", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "early_win");
    // It is for moneylines alone, and for the NBA unless another sport is picked.
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");
    expect(screen.queryByLabelText("Moneyline")).toBeNull();
    type("Name", "Ten up");
    type("Lead it needs, in points", "10");
    type("Stake up to, in dollars", "25");
    type("Teams", "Celtics");
    type("Longest odds", "+400");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Ten up",
      book: "fanduel",
      kind: "early_win",
      margin: 10,
      max_stake: 25,
      games: ["Celtics"],
      max_odds: 400,
    });
    // The next one starts with the NBA as well.
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");

    type("Name", "Ten up in football");
    type("Lead it needs, in points", "10");
    type("Stake up to, in dollars", "25");
    pick("Sport", "americanfootball_nfl");
    add();
    await screen.findAllByText("Added to the promotions file:");

    expect(sent(3)).toEqual({
      name: "Ten up in football",
      book: "fanduel",
      kind: "early_win",
      margin: 10,
      max_stake: 25,
      sport: "americanfootball_nfl",
    });
  });

  it("sends a King of the Court's pool and its one night, and asks for no sport or teams", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "king_of_the_court");
    for (const label of ["Sport", "Teams", "Moneyline", "First day of games"]) {
      expect(screen.queryByLabelText(label)).toBeNull();
    }
    type("Name", "Tuesday king");
    pick("Book", "draftkings");
    type("Qualifying stake, in dollars", "5");
    type("Bonus bets shared out, in dollars", "1000000");
    type("Day of the games", "2027-01-05");
    type("Shortest odds", "-200");
    add();
    await screen.findByText("Added to the promotions file:");

    // Who enters is left to the tool's estimate when the box is empty.
    expect(sent(1)).toEqual({
      name: "Tuesday king",
      book: "draftkings",
      kind: "king_of_the_court",
      stake: 5,
      pool: 1000000,
      kickoff_from: "2027-01-05",
      kickoff_to: "2027-01-05",
      min_odds: -200,
    });
  });

  it("goes back to the sport before an Early Win when another kind follows it", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "early_win");
    pick("Kind", "bonus_bet");
    // The NBA was the Early Win's, so the NFL, every other kind's default, is back.
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "americanfootball_nfl");
    type("Name", "Football bonus");
    type("Amount, in dollars", "10");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({ name: "Football bonus", book: "fanduel", kind: "bonus_bet", amount: 10 });

    // A sport picked before the Early Win comes back after it.
    pick("Sport", "basketball_ncaab");
    pick("Kind", "early_win");
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");
    pick("Kind", "profit_boost");
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "basketball_ncaab");

    // One picked while it was an Early Win is kept.
    pick("Kind", "early_win");
    pick("Sport", "icehockey_nhl");
    pick("Kind", "no_sweat");
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "icehockey_nhl");
  });

  it("goes back to the NFL for the next kind after an Early Win is added", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "early_win");
    type("Name", "Ten up");
    type("Lead it needs, in points", "10");
    type("Stake up to, in dollars", "25");
    add();
    await screen.findByText("Added to the promotions file:");
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "basketball_nba");

    pick("Kind", "profit_boost");
    expect(screen.getByLabelText("Sport")).toHaveProperty("value", "americanfootball_nfl");
  });

  it("sends the sports typed in when the sport is not one listed", async () => {
    await openPage({ "POST /api/promos": added });
    type("Name", "Fight night");
    type("Amount, in dollars", "10");
    pick("Sport", "another");
    type("Sport keys", "mma_mixed_martial_arts, boxing_boxing");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({ sport: ["mma_mixed_martial_arts", "boxing_boxing"] });
  });

  it("sends the alternate spreads and totals ticked for a kind that takes them", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "parlay_boost");
    type("Name", "Alternate boost");
    type("Boost, in percent", "25");
    type("Stake up to, in dollars", "10");
    type("Legs", "2");
    fireEvent.click(screen.getByLabelText("Alternate spread"));
    fireEvent.click(screen.getByLabelText("Alternate total"));
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({
      markets: ["h2h", "spreads", "totals", "alternate_spreads", "alternate_totals"],
    });
  });

  it.each([
    ["bonus_bet", "Amount, in dollars"],
    ["no_sweat", "Stake up to, in dollars"],
  ])("sends the alternate lines ticked for a %s, and says what they cost", async (kind, size) => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", kind);
    type("Name", "Long odds");
    type(size, "10");
    expect(screen.getByText("Each alternate market ticked costs a credit for each game read.")).toBeTruthy();
    // It takes no player props, so it has no box for them.
    expect(screen.queryByLabelText("Prop markets")).toBeNull();
    fireEvent.click(screen.getByLabelText("Alternate spread"));
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({ kind, markets: ["h2h", "spreads", "totals", "alternate_spreads"] });
  });

  it("offers no alternate lines to a kind that cannot be used on them, and sends none", async () => {
    await openPage({ "POST /api/promos": added });
    fireEvent.click(screen.getByLabelText("Alternate total"));
    pick("Kind", "deposit_match");

    expect(screen.getByLabelText("Total")).toBeTruthy();
    expect(screen.queryByLabelText("Alternate total")).toBeNull();
    expect(screen.queryByText(/Each alternate market ticked/)).toBeNull();
    type("Name", "Match");
    type("Bonus, in dollars", "10");
    add();
    await screen.findByText("Added to the promotions file:");

    // Ticked for the kind picked before, it is left out, and so is the file's default.
    expect(sent(1)).not.toHaveProperty("markets");
  });

  it("sends a market ticked off, and none at all, for the service to check", async () => {
    await openPage({ "POST /api/promos": added });
    type("Name", "No markets");
    pick("Sport", "basketball_nba");
    for (const market of ["Moneyline", "Spread", "Total"]) fireEvent.click(screen.getByLabelText(market));
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({ sport: "basketball_nba", markets: [] });
  });

  it("sends a no-sweat bet refunded in cash, with no bonus bet value", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "no_sweat");
    type("Name", "Cash back");
    type("Stake up to, in dollars", "100");
    type("Refund, in percent", "50");
    expect(screen.getByLabelText("Bonus bets counted at, in percent")).toBeTruthy();
    pick("Refund paid in", "cash");
    expect(screen.queryByLabelText("Bonus bets counted at, in percent")).toBeNull();
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Cash back",
      book: "fanduel",
      kind: "no_sweat",
      max_stake: 100,
      refund: 50,
      refund_as: "cash",
    });
  });

  it("sends a deposit match's wagering in dollars or as a playthrough", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "deposit_match");
    type("Name", "Deposit");
    type("Bonus, in dollars", "100");
    type("Playthrough, times the bonus", "10");
    fireEvent.click(screen.getByLabelText("In dollars"));
    type("Wagering, in dollars", "500");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Deposit",
      book: "fanduel",
      kind: "deposit_match",
      amount: 100,
      wagering: 500,
    });
  });

  it("sends a bet-and-get's bonus bets, or a reward that is not one", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "bet_and_get");
    type("Name", "Bet five");
    type("Qualifying stake, in dollars", "5");
    type("Bonus bets, in dollars", "150");
    type("Bonus bets counted at, in percent", "65");
    fireEvent.click(screen.getByLabelText("Paid only if the bet wins"));
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({ stake: 5, bonus: 150, bonus_bet_value: 65, requires_win: true });

    pick("Kind", "bet_and_get");
    type("Name", "Music");
    type("Qualifying stake, in dollars", "50");
    fireEvent.click(screen.getByLabelText("Something else"));
    expect(screen.queryByLabelText("Bonus bets, in dollars")).toBeNull();
    type("Reward", "A month of music");
    type("Its worth to you, in dollars", "5");
    fireEvent.click(screen.getByLabelText("Wagered over more than one bet"));
    add();
    await screen.findAllByText("Added to the promotions file:");

    expect(sent(3)).toEqual({
      name: "Music",
      book: "fanduel",
      kind: "bet_and_get",
      stake: 50,
      reward: "A month of music",
      reward_value: 5,
      over_several_bets: true,
    });
  });

  it("sends a parlay boost for that many legs or more, or one that grows with the legs", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "parlay_boost");
    type("Name", "Three or more");
    type("Boost, in percent", "25");
    type("Legs", "3");
    fireEvent.click(screen.getByLabelText("Or more legs"));
    type("Shortest odds for a leg", "-300");
    type("Stake up to, in dollars", "10");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Three or more",
      book: "fanduel",
      kind: "parlay_boost",
      boost: 25,
      min_legs: 3,
      min_leg_odds: -300,
      max_stake: 10,
      parlay_type: "any",
    });

    type("Name", "Growing");
    fireEvent.click(screen.getByLabelText("Grows with the legs"));
    expect(screen.queryByLabelText("Boost, in percent")).toBeNull();
    type("2 legs", "5");
    type("4 legs", "20");
    type("Stake up to, in dollars", "10");
    pick("Parlays it takes", "across_games");
    add();
    await screen.findAllByText("Added to the promotions file:");

    expect(sent(3)).toEqual({
      name: "Growing",
      book: "fanduel",
      kind: "parlay_boost",
      boost_by_legs: { "2": 5, "4": 20 },
      max_stake: 10,
      parlay_type: "across_games",
    });
  });

  it("sends that a boost takes SGP+ or SGPx, but not beside parlays across games only", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "parlay_boost");
    type("Name", "SGP(x)");
    type("Boost, in percent", "25");
    type("Legs", "3");
    type("Stake up to, in dollars", "10");
    fireEvent.click(screen.getByLabelText("It also takes SGP+ or SGPx"));
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toMatchObject({ parlay_type: "any", sgp_plus: true });

    pick("Kind", "profit_boost");
    expect(screen.queryByLabelText("It also takes SGP+ or SGPx")).toBeNull();
    type("Name", "Single or parlay");
    type("Boost, in percent", "25");
    type("Stake up to, in dollars", "10");
    fireEvent.click(screen.getByLabelText("It also takes a parlay"));
    fireEvent.click(screen.getByLabelText("It also takes SGP+ or SGPx"));
    pick("Parlays it takes", "across_games");
    expect(screen.queryByLabelText("It also takes SGP+ or SGPx")).toBeNull();
    add();
    await screen.findAllByText("Added to the promotions file:");

    expect(sent(3)).toMatchObject({ parlays: true, parlay_type: "across_games" });
    expect(sent(3)).not.toHaveProperty("sgp_plus");
  });

  it("sends parlay insurance", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "parlay_insurance");
    type("Name", "Cover");
    type("Legs", "4");
    type("Stake up to, in dollars", "25");
    type("Refund, in percent", "100");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Cover",
      book: "fanduel",
      kind: "parlay_insurance",
      legs: 4,
      max_stake: 25,
      refund: 100,
    });
  });

  it("sends a boosted price on a player prop with its game and its day", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "boosted_price");
    expect(screen.queryByLabelText("Shortest odds")).toBeNull();
    type("Name", "Points boost");
    type("Boosted odds", "+130");
    type("Stake up to, in dollars", "25");
    pick("Market", "prop");
    type("Prop market", "player_points, player_points_alternate");
    type("Player", "Made-up Player");
    type("Pick", "Over");
    type("Line", "29.5");
    type("Team", "Celtics");
    type("Day of the game", "2026-12-20");
    pick("Sport", "basketball_nba");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Points boost",
      book: "fanduel",
      kind: "boosted_price",
      odds: 130,
      max_stake: 25,
      market: ["player_points", "player_points_alternate"],
      player: "Made-up Player",
      pick: "Over",
      point: 29.5,
      sport: "basketball_nba",
      games: ["Celtics"],
      kickoff_to: "2026-12-20",
    });
  });

  it("sends a boosted price on a moneyline with no player", async () => {
    await openPage({ "POST /api/promos": added });
    pick("Kind", "boosted_price");
    type("Name", "Chiefs to win");
    type("Boosted odds", "-110");
    type("Stake up to, in dollars", "25");
    type("Pick", "Chiefs");
    type("Team", "Chiefs");
    type("Day it expires", "2026-12-20");
    add();
    await screen.findByText("Added to the promotions file:");

    expect(sent(1)).toEqual({
      name: "Chiefs to win",
      book: "fanduel",
      kind: "boosted_price",
      odds: -110,
      max_stake: 25,
      market: "h2h",
      pick: "Chiefs",
      games: ["Chiefs"],
      expires: "2026-12-20",
    });
  });

  it("says why in the service's words when a promotion cannot be added, and keeps what was typed", async () => {
    const asked = await openPage({
      "POST /api/promos": new Refusal(
        422,
        "The promotion cannot be added:\n  Fill in Amount, in dollars.\n  Shortest odds are longer than Longest odds.",
      ),
    });
    type("Name", "Sunday bonus");
    type("Shortest odds", "+300");
    type("Longest odds", "-200");

    add();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Fill in Amount, in dollars.");
    expect(alert.textContent).toContain("Shortest odds are longer than Longest odds.");
    expect(screen.getByLabelText("Name")).toHaveProperty("value", "Sunday bonus");
    expect(screen.getByLabelText("Shortest odds")).toHaveProperty("value", "+300");
    expect(sent(1)).toMatchObject({ min_odds: 300, max_odds: -200 });
    // Nothing was added, so the page is not read again.
    expect(asked).toEqual(["/api/promos", "POST /api/promos"]);
  });

  it("sends a figure that is not a number as typed, for the service to say why", async () => {
    await openPage({ "POST /api/promos": new Refusal(422, "The promotion cannot be added.") });
    type("Name", "Sunday bonus");
    type("Amount, in dollars", "ten");

    add();
    await screen.findByRole("alert");

    expect(sent(1)).toMatchObject({ amount: "ten" });
  });

  it("is there while no promotion has been entered, to make the file with", async () => {
    serve({
      "/api/promos": {
        ...promosUnread,
        promotions: [],
        entered: [],
        remarks: ["There is no promotions file at promos.toml yet. Add a promotion here, which makes it."],
      },
    });

    open(links.promos);

    expect(await screen.findByText("Add a promotion")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
  });
});

describe("taking a promotion out", () => {
  it("asks first, then takes it out, says what was taken out and reloads the page", async () => {
    const answers: Record<string, unknown> = {
      "/api/promos": promosRead,
      "POST /api/promos/remove": removed,
    };
    const asked = serve(answers);
    open(links.promos);
    const card = (await screen.findByRole("heading", { name: /^Sunday boost:/ })).closest("section");
    if (card === null) throw new Error("no card for the Sunday boost");

    fireEvent.click(within(card).getByRole("button", { name: "Remove Sunday boost" }));
    expect(within(card).getByText("Take Sunday boost out of the promotions file?")).toBeTruthy();
    // Nothing goes until it is confirmed.
    expect(asked).toEqual(["/api/promos"]);
    answers["/api/promos"] = { ...promosRead, promotions: promosRead.promotions.slice(1), entered: promosRead.entered.slice(1) };
    fireEvent.click(within(card).getByRole("button", { name: "Remove it" }));

    const said = await screen.findByText("Removed from the promotions file:");
    expect(said.closest("[role=status]")).toBeTruthy();
    expect(asked).toEqual(["/api/promos", "POST /api/promos/remove", "/api/promos"]);
    expect(sent(1)).toEqual({ name: "Sunday boost" });
    expect(await screen.findByRole("button", { name: "Remove Parlay cover" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Remove Sunday boost" })).toBeNull();
  });

  it("says no more that it was taken out once it may have been added again", async () => {
    serve({
      "/api/promos": promosRead,
      "POST /api/promos/remove": removed,
      "POST /api/promos": AWAY,
    });
    open(links.promos);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Sunday boost" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));
    await screen.findByText("Removed from the promotions file:");

    add();

    expect((await screen.findByRole("alert")).textContent).toMatch(/^This may have gone through\./);
    expect(screen.queryByText("Removed from the promotions file:")).toBeNull();
  });

  it("keeps it when asked to", async () => {
    const asked = serve({ "/api/promos": promosRead });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Remove Two-leg boost" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));

    expect(screen.queryByText(/out of the promotions file\?$/)).toBeNull();
    expect(screen.getByRole("button", { name: "Remove Two-leg boost" })).toBeTruthy();
    expect(asked).toEqual(["/api/promos"]);
  });

  it("says why in the service's words when it cannot be taken out", async () => {
    serve({
      "/api/promos": promosRead,
      "POST /api/promos/remove": new Refusal(409, "No promotion in the promotions file is named 'Parlay cover'"),
    });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Remove Parlay cover" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "No promotion in the promotions file is named 'Parlay cover'",
    );
    expect(screen.getByRole("button", { name: "Remove it" })).toHaveProperty("disabled", false);
  });
});
