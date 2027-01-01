import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { READ_BEFORE, READ_LATER, READ_SINCE } from "./BetForms";
import { betDetails, betsPage, item, noBetsPage } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, headersSent, held, open, Refusal, serve } from "./testing";
import type { BetChanged, BetItem, BetsPage } from "./types";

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

const COWBOYS = "3. Dallas Cowboys +3.5 -105 at DraftKings";
const OVER = "2. Over 44.5 -110 at FanDuel";
const PACKERS = "1. Green Bay Packers moneyline +130 at FanDuel";

const CHANGED =
  "Bet #3 changed after the page showed it, so its result was left as it was. It now shows as it is: " +
  "pick its result again if it should still change.";

/** What the service says of a bet still open that changed after the page loaded. */
const LEFT_OPEN =
  "Bet #3 changed after the page showed it, so it was left open. It now shows as it is: " +
  "pick its result again to settle it.";

/** The log with one bet as it is now, changed after the page loaded. */
function withBet(id: number, changes: Partial<BetItem>): BetsPage {
  return { ...betsPage, bets: betsPage.bets.map((bet) => (bet.id === id ? { ...bet, ...changes } : bet)) };
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

/** The id each Add a bet form was sent with, in the order they were sent. */
function formIds(): string[] {
  const bets = bodiesSent().filter((body) => typeof body === "string" && body.includes('"form_id"'));
  return bets.map((body) => (JSON.parse(body as string) as { form_id: string }).form_id);
}

/** An id as the browser makes one, which the service takes (`form_id` in api/reports.py). */
const AN_ID: unknown = expect.stringMatching(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/);

/**
 * Open the Bets page, served from `answers`, with the made-up log unless they give another.
 * A test can change `answers` afterwards, for what the service says next.
 */
async function openLog(answers: Record<string, unknown> = {}) {
  answers["/api/bets"] ??= betsPage;
  const asked = serve(answers);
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
      form_id: AN_ID,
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
      form_id: AN_ID,
    });
    // The next bet keeps the book and the way its game is named.
    expect(screen.getByLabelText("Book")).toHaveProperty("value", "draftkings");
    expect(screen.getByLabelText("Game")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Kickoff time")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Time placed")).toHaveProperty("value", "");
  });

  it("logs a bet at each of the books it lists", async () => {
    await openLog({ "POST /api/bets": logged });
    const book = screen.getByLabelText<HTMLSelectElement>("Book");
    const offered = [...book.options].map((option) => [option.value, option.text]);
    expect(offered).toEqual([
      ["fanduel", "FanDuel"],
      ["draftkings", "DraftKings"],
      ["betmgm", "BetMGM"],
      ["fanatics", "Fanatics"],
    ]);

    fireEvent.change(book, { target: { value: "fanatics" } });
    type("Team", "chiefs");
    type("Pick", "cowboys");
    type("Odds", "180");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await screen.findByText(/^Logged bet #4/);
    expect(sent(1)).toMatchObject({ book: "fanatics", game: "chiefs" });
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
      form_id: AN_ID,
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
      form_id: AN_ID,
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

describe("the id a form is sent with", () => {
  const lost = { "POST /api/bets": AWAY };

  function press() {
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
  }

  /** Fill in a bet and send it, and wait for what is said of it. */
  async function send(role: "alert" | "status") {
    type("Team", "chiefs");
    type("Pick", "cowboys");
    type("Odds", "+180");
    type("Stake", "10");
    press();
    await screen.findByRole(role);
  }

  it("stays the same when the same form is sent again after its answer was lost", async () => {
    const answers: Record<string, unknown> = { ...lost };
    await openLog(answers);
    await send("alert");
    press();
    await screen.findByRole("alert");
    answers["POST /api/bets"] = logged;
    press();
    await screen.findByText(/^Logged bet #4/);

    const [first] = formIds();
    expect(first).toEqual(AN_ID);
    expect(formIds()).toEqual([first, first, first]);
    // The rest of the form was the same too, which the service goes by as well.
    expect(new Set(bodiesSent().filter((body) => body !== undefined)).size).toBe(1);
  });

  it("stays the same when the same form is sent again after it was refused", async () => {
    await openLog({ "POST /api/bets": new Refusal(409, "The bet log could not be read.") });
    await send("alert");
    press();
    await screen.findByRole("alert");

    const [first, second] = formIds();
    expect(second).toBe(first);
  });

  it("is new once a bet is logged, so the same bet filled in again is another", async () => {
    await openLog({ "POST /api/bets": logged });
    await send("status");
    // The form is another one already, before anything is filled in.
    press();
    await screen.findByRole("status");
    await send("status");

    expect(formIds()).toEqual([AN_ID, AN_ID, AN_ID]);
    expect(new Set(formIds()).size).toBe(3);
  });

  it.each<[string, () => void]>([
    [
      "a box",
      () => {
        type("Note", "Made up");
      },
    ],
    [
      "a day",
      () => {
        type("Day placed", "2026-12-09");
      },
    ],
    [
      "a choice from a list",
      () => {
        type("Book", "draftkings");
      },
    ],
    [
      "the way the game is named",
      () => {
        fireEvent.click(screen.getByLabelText("In my own words"));
      },
    ],
    [
      "a tick",
      () => {
        fireEvent.click(screen.getByLabelText("The stake was a bonus bet"));
      },
    ],
  ])("is new once %s in the form changes, as that may be another bet", async (_, change) => {
    await openLog({ ...lost });
    await send("alert");
    change();
    press();
    await screen.findByRole("alert");

    const [first, second] = formIds();
    expect(second).toEqual(AN_ID);
    expect(second).not.toBe(first);
  });

  it("is another one on a page opened anew, also with nothing filled in", async () => {
    await openLog({ ...lost });
    press();
    await screen.findByRole("alert");
    const [first] = formIds();
    cleanup();

    await openLog({ ...lost });
    press();
    await screen.findByRole("alert");

    const [second] = formIds();
    expect(second).toEqual(AN_ID);
    expect(second).not.toBe(first);
  });
});

describe("a bet whose answer was lost", () => {
  const LOST = /^This may have gone through\. Look before you try again\. /;
  const NEW = "4. Dallas Cowboys moneyline +180 at FanDuel";

  /** The log once it has the bet that was sent. */
  function withNew(): BetsPage {
    const [first] = betsPage.bets;
    if (first === undefined) throw new Error("the made-up log has no bet");
    return { ...betsPage, bets: [{ ...first, id: 4, version: "made-up-4", item: item(NEW) }, ...betsPage.bets] };
  }

  async function wait(seconds: number) {
    await act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
  }

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** Fill in the form and send it, while the service is away. */
  async function sendAndLose(answers: Record<string, unknown>) {
    answers["POST /api/bets"] = AWAY;
    const asked = await openLog(answers);
    type("Team", "chiefs");
    type("Pick", "cowboys");
    type("Odds", "+180");
    type("Stake", "10");
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);
    return asked;
  }

  it("reads the bets again once the service is back, and says so, keeping what was typed", async () => {
    const answers: Record<string, unknown> = {};
    const asked = await sendAndLose(answers);
    answers["/api/bets"] = AWAY;

    // Until then a look at the bets would miss it, and the form says so.
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);
    await wait(5);
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "/api/bets"]);
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);
    expect(screen.queryByText(NEW)).toBeNull();

    answers["/api/bets"] = withNew();
    await wait(5);
    expect(await screen.findByText(NEW)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);
    expect(screen.getByRole("alert").textContent).toMatch(LOST);
    expect(screen.getByLabelText("Team")).toHaveProperty("value", "chiefs");
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+180");
    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "10");
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "/api/bets", "/api/bets"]);
  });

  it("goes on reading for the minute it says to wait, so a bet saved late shows, and then stops", async () => {
    const answers: Record<string, unknown> = {};
    const asked = await sendAndLose(answers);
    await wait(56);
    expect(screen.queryByText(NEW)).toBeNull();
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);

    // The service needed most of a minute to look up the game.
    answers["/api/bets"] = withNew();
    await wait(5);

    expect(screen.getByText(NEW)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(READ_LATER);
    const before = asked.length;
    await wait(60);
    expect(asked).toHaveLength(before);
    expect(asked.filter((each) => each.startsWith("POST"))).toHaveLength(1);
  });

  it("goes on until the service is back, and then needs one read a minute after", async () => {
    const answers: Record<string, unknown> = {};
    const asked = await sendAndLose(answers);
    answers["/api/bets"] = AWAY;
    await wait(120);
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);

    answers["/api/bets"] = withNew();
    await wait(5);

    expect(screen.getByText(NEW)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(READ_LATER);
    const before = asked.length;
    await wait(60);
    expect(asked).toHaveLength(before);
  });

  it("reads on after a read made as the app is opened again, which can be too early", async () => {
    const answers: Record<string, unknown> = {};
    const asked = await sendAndLose(answers);
    await wait(1);
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await wait(0.1);
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "/api/bets"]);
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);

    answers["/api/bets"] = withNew();
    await wait(5);

    expect(screen.getByText(NEW)).toBeTruthy();
  });

  it("gives the service time to finish before it reads the bets again", async () => {
    const asked = await sendAndLose({});

    await wait(4);
    expect(asked).toEqual(["/api/bets", "POST /api/bets"]);
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);
    await wait(1);
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "/api/bets"]);
  });

  it("starts over when it is sent again and lost again", async () => {
    await sendAndLose({});
    await wait(61);
    expect(screen.getByRole("status").textContent).toBe(READ_LATER);

    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    await screen.findByRole("alert");

    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);
    await wait(5);
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);
    await wait(56);
    expect(screen.getByRole("status").textContent).toBe(READ_LATER);
  });

  it("does not take a read begun before the second loss as one made since", async () => {
    const answers: Record<string, unknown> = {};
    await sendAndLose(answers);
    const slow = held();
    answers["/api/bets"] = slow.answer;
    await wait(5);
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    await screen.findByRole("alert");

    slow.give(betsPage);
    await wait(0.1);
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);

    answers["/api/bets"] = withNew();
    await wait(5);
    expect(screen.getByText(NEW)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);
  });

  it("does not say that the bets were read before it was sent when they were read while it was", async () => {
    const slow = held();
    const answers: Record<string, unknown> = {
      "POST /api/bets": slow.answer,
      "POST /api/bets/3/settle": settled,
    };
    const asked = await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    await wait(3);
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    await screen.findByText("It won $9.52.");
    await wait(2);
    expect(asked).toEqual(["/api/bets", "POST /api/bets", "POST /api/bets/3/settle", "/api/bets"]);

    answers["/api/bets"] = AWAY;
    slow.give(AWAY);
    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);

    expect(screen.queryByText(READ_BEFORE)).toBeNull();
    expect(screen.getByText(READ_SINCE)).toBeTruthy();
    // A read made while the bet was on its way is not one made a minute after.
    await wait(70);
    expect(screen.getByText(READ_SINCE)).toBeTruthy();
    answers["/api/bets"] = withNew();
    await wait(5);
    expect(screen.getByText(READ_LATER)).toBeTruthy();
    expect(screen.getByText(NEW)).toBeTruthy();
  });

  it.each([
    ["back by ten minutes before the bet is sent", -600, 0],
    ["back by ten minutes after its answer is lost", 0, -600],
    ["on by ten minutes after its answer is lost", 0, 600],
  ])("finds the bet when the device's clock is put %s", async (_, before, after) => {
    const jump = (seconds: number) => {
      vi.setSystemTime(Date.now() + seconds * 1000);
    };
    const answers: Record<string, unknown> = { "POST /api/bets": AWAY };
    await openLog(answers);
    await wait(20);
    jump(before);
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    await screen.findByRole("alert");
    jump(after);
    expect(screen.getByRole("status").textContent).toBe(READ_BEFORE);
    await wait(20);
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);

    answers["/api/bets"] = withNew();
    await wait(5);

    expect(screen.getByText(NEW)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(READ_SINCE);
  });

  it("goes by its own loss when another form's answer is lost later", async () => {
    await sendAndLose({ "POST /api/bets/3/settle": AWAY });
    await wait(61);
    expect(screen.getByRole("status").textContent).toBe(READ_LATER);

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    await waitFor(() => {
      expect(screen.getAllByRole("alert")).toHaveLength(2);
    });

    expect(screen.getByRole("status").textContent).toBe(READ_LATER);
  });

  it("keeps a bet logged meanwhile in the list when an older read ends after it", async () => {
    const answers: Record<string, unknown> = { "POST /api/bets/3/settle": AWAY, "POST /api/bets": logged };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    await screen.findByRole("alert");
    const slow = held();
    answers["/api/bets"] = slow.answer;
    await wait(6);

    answers["/api/bets"] = withNew();
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));
    expect(await screen.findByText(NEW)).toBeTruthy();
    slow.give(betsPage);
    await wait(0.1);

    expect(screen.getByText(NEW)).toBeTruthy();
  });

  it("says nothing of the bets below when the service refuses the bet", async () => {
    const answers: Record<string, unknown> = {};
    await sendAndLose(answers);
    await wait(5);
    answers["POST /api/bets"] = new Refusal(422, "Fill in Odds.");

    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toBe("Fill in Odds.");
    });
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("shows a bet settled all the same as settled, and does not ask to settle it again", async () => {
    const answers: Record<string, unknown> = { "POST /api/bets/3/settle": AWAY };
    await openLog(answers);
    answers["/api/bets"] = AWAY;
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);

    answers["/api/bets"] = withBet(3, { open: false, settled: { result: "won", payout: null } });
    await wait(5);

    expect(await screen.findByRole("button", { name: "Change result of bet 3" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Settle bet 3" })).toBeNull();
    expect(screen.getByRole("alert").textContent).toMatch(LOST);
  });

  it("takes away what an earlier change to the bet said, and nothing said of another", async () => {
    const answers: Record<string, unknown> = {
      "POST /api/bets/2/edit": { lines: [item("Corrected bet #2: Over 44.5 -110 at FanDuel, $11.00")] },
      "POST /api/bets/3/settle": settled,
    };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Correct bet 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Correct it" }));
    await screen.findByText(/^Corrected bet #2/);
    answers["/api/bets"] = withBet(3, { open: false, settled: { result: "won", payout: null } });
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    fireEvent.click(await screen.findByRole("button", { name: "Change result of bet 3" }));
    expect(screen.getByText("It won $9.52.")).toBeTruthy();

    // The service makes it lost, and its answer is lost.
    answers["POST /api/bets/3/settle"] = AWAY;
    answers["/api/bets"] = withBet(3, {
      open: false,
      settled: { result: "lost", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
    });
    fireEvent.click(screen.getByRole("button", { name: "Change it" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);
    expect(await screen.findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    expect(screen.queryByText(/^Settled bet #3 as won/)).toBeNull();
    expect(screen.getByText(/^Corrected bet #2/)).toBeTruthy();
  });

  it("leaves what an earlier change said when the service refuses a later one", async () => {
    const answers: Record<string, unknown> = { "POST /api/bets/3/settle": settled };
    await openLog(answers);
    answers["/api/bets"] = withBet(3, { open: false, settled: { result: "won", payout: null } });
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    fireEvent.click(await screen.findByRole("button", { name: "Change result of bet 3" }));
    answers["POST /api/bets/3/settle"] = new Refusal(409, "Made-up refusal.");

    fireEvent.click(screen.getByRole("button", { name: "Change it" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Made-up refusal.");
    expect(screen.getByText("It won $9.52.")).toBeTruthy();
  });

  it.each([
    ["correcting it", "Correct bet 3", "Correct it", "edit"],
    ["removing it", "Remove bet 3", "Remove it", "remove"],
  ])("takes it away after %s was lost too", async (_, opens, sends, path) => {
    await openLog({ "POST /api/bets/3/settle": settled, [`POST /api/bets/3/${path}`]: AWAY });
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    await screen.findByText("It won $9.52.");

    fireEvent.click(screen.getByRole("button", { name: opens }));
    fireEvent.click(screen.getByRole("button", { name: sends }));

    expect((await screen.findByRole("alert")).textContent).toMatch(LOST);
    expect(screen.queryByText("It won $9.52.")).toBeNull();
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
    expect(screen.queryByRole("button", { name: "Change result of bet 3" })).toBeNull();
  });

  it("records the result, says what the service said in the bet's place and reloads the log", async () => {
    const asked = await openLog({ "POST /api/bets/3/settle": settled });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect(await screen.findByText("Settled bet #3 as won: Dallas Cowboys +3.5 -105 at DraftKings, $10.00")).toBeTruthy();
    expect(screen.getByText("It won $9.52.")).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "POST /api/bets/3/settle", "/api/bets"]);
    // The bet goes as the page showed it, so one changed since is not settled.
    expect(sent(1)).toEqual({ version: "c3a1f0e29b7d4a65", result: "won" });
    // The form goes once the bet is settled, so it cannot be settled twice from what the page
    // showed before. The log read again here still shows it open.
    expect(screen.queryByRole("button", { name: "Settle bet 3" })).toBeNull();
  });

  it("keeps a bet settled here among the open bets, where its result can be changed", async () => {
    const answers: Record<string, unknown> = { "/api/bets": betsPage, "POST /api/bets/3/settle": settled };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    answers["/api/bets"] = withBet(3, {
      version: "4d5c6b7a8f9e0d1c",
      open: false,
      settled: { result: "won", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Won $9.52."),
    });

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    const bet = within(card(COWBOYS));
    expect(await bet.findByText("Placed Thu Dec 17. Stake $10.00. Won $9.52.")).toBeTruthy();
    expect(bet.getByText("It won $9.52.")).toBeTruthy();
    expect(bet.getByRole("button", { name: "Change result of bet 3" })).toBeTruthy();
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
          settled: null,
          item: item(fourth, "Placed Sat Dec 19. Stake $10.00. Open."),
          details: betDetails({ pick: "Kansas City Chiefs", odds: "-150", placed_day: "2026-12-19" }),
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
        bets: betsPage.bets.map((bet) => (bet.id === 1 ? { ...bet, open: true, settled: null } : bet)),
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
    expect(sent(1)).toEqual({ version: "c3a1f0e29b7d4a65", result: "cash_out", payout: 12.5 });
  });

  it("says why in the service's words when a bet cannot be settled, and keeps the form", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(409, "The bet cannot be saved:\n  A cashed-out bet needs its payout."),
    };
    const asked = await openLog(answers);
    const bet = within(card(COWBOYS));
    fireEvent.change(bet.getByLabelText("Result"), { target: { value: "cash_out" } });

    fireEvent.click(bet.getByRole("button", { name: "Settle bet 3" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("The bet cannot be saved:\n  A cashed-out bet needs its payout.");
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/3/settle", "/api/bets"]);
    });
    expect(bet.getByLabelText("Result")).toHaveProperty("value", "cash_out");
    expect(bet.getByRole("button", { name: "Settle bet 3" })).toHaveProperty("disabled", false);
  });

  it("sends the bet as it is now once a bet changed since the page loaded is refused", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(409, LEFT_OPEN),
    };
    const asked = await openLog(answers);
    // Bet 3's closing price was kept after the page loaded, so the log read again shows it
    // still open, with another version.
    answers["/api/bets"] = withBet(3, { version: "5e6f7a8b9c0d1e2f" });
    fireEvent.change(within(card(COWBOYS)).getByLabelText("Result"), { target: { value: "lost" } });

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect((await within(card(COWBOYS)).findByRole("alert")).textContent).toBe(LEFT_OPEN);
    await waitFor(() => {
      expect(asked).toHaveLength(3);
    });
    expect(within(card(COWBOYS)).getByLabelText("Result")).toHaveProperty("value", "lost");
    answers["POST /api/bets/3/settle"] = settled;
    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));
    await screen.findByText("It won $9.52.");
    expect(sent(3)).toEqual({ version: "5e6f7a8b9c0d1e2f", result: "lost" });
  });

  it("keeps the refusal in view when the bet now shows as settled, under Change result", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(409, CHANGED),
    };
    await openLog(answers);
    // Bet 3 was settled from the command line after the page loaded.
    answers["/api/bets"] = withBet(3, {
      version: "9f0e1d2c3b4a5968",
      open: false,
      settled: { result: "lost", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
    });

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect(await within(card(COWBOYS)).findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    const bet = within(card(COWBOYS));
    expect(bet.getByRole("alert").textContent).toBe(CHANGED);
    expect(bet.queryByRole("button", { name: "Settle bet 3" })).toBeNull();
    expect(bet.getByRole("button", { name: "Change result of bet 3" })).toBeTruthy();
  });

  it("keeps a bet settled elsewhere among the open bets, with the refusal under it", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(409, CHANGED),
    };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    // Bet 3 was settled from the command line after the page loaded.
    answers["/api/bets"] = withBet(3, {
      version: "9f0e1d2c3b4a5968",
      open: false,
      settled: { result: "lost", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
    });

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect(await within(card(COWBOYS)).findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([CHANGED]);
    expect(within(card(COWBOYS)).getByRole("button", { name: "Change result of bet 3" })).toBeTruthy();
  });

  it("drops a refusal once the bet is settled here, so it is not shown should the bet go later", async () => {
    const payoutNeeded = "The bet cannot be saved:\n  A cashed-out bet needs its payout.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(422, payoutNeeded),
    };
    const asked = await openLog(answers);
    const bet = within(card(COWBOYS));
    fireEvent.change(bet.getByLabelText("Result"), { target: { value: "cash_out" } });
    fireEvent.click(bet.getByRole("button", { name: "Settle bet 3" }));
    expect((await bet.findByRole("alert")).textContent).toBe(payoutNeeded);
    await waitFor(() => {
      expect(asked).toHaveLength(3);
    });
    // Settled with what the book paid back, then removed elsewhere before the log is read again.
    answers["POST /api/bets/3/settle"] = settled;
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 2 bets",
      bets: betsPage.bets.filter((one) => one.id !== 3),
    };

    fireEvent.change(bet.getByLabelText("Paid back"), { target: { value: "12.50" } });
    fireEvent.click(bet.getByRole("button", { name: "Settle bet 3" }));

    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(screen.queryAllByRole("alert")).toEqual([]);
  });

  it("says so above the list when the bet was removed elsewhere before it was settled", async () => {
    const elsewhere =
      'Bet #3 was removed from the log on Sun Dec 13, 4:20 PM EST: "from the command line". ' +
      "Its whole row is kept in bets.history.csv.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/settle": new Refusal(409, elsewhere),
    };
    const asked = await openLog(answers);
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 2 bets",
      bets: betsPage.bets.filter((bet) => bet.id !== 3),
    };

    fireEvent.click(screen.getByRole("button", { name: "Settle bet 3" }));

    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "POST /api/bets/3/settle", "/api/bets"]);
    expect(screen.queryByRole("heading", { name: COWBOYS })).toBeNull();
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([elsewhere]);
  });
});

describe("changing a settled bet's result", () => {
  function card(title: string) {
    const found = screen.getByRole("heading", { name: title }).closest("section");
    if (found === null) throw new Error("each bet has a card");
    return within(found);
  }

  const resettled: BetChanged = {
    lines: [
      item("Settled bet #2 again as won, in place of lost: Over 44.5 -110 at FanDuel, $20.00", "It won $18.18. Before, it lost $20.00."),
      item('Its earlier row is kept in bets.history.csv, with when it was changed and why: "picked the wrong result".'),
    ],
  };

  it("is offered under each settled bet, starting from how it ended, and asks nothing until opened", async () => {
    const asked = await openLog();

    expect(card(OVER).queryByLabelText("Result")).toBeNull();
    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.click(card(PACKERS).getByRole("button", { name: "Change result of bet 1" }));

    expect(card(OVER).getByText("Change the result of bet 2?")).toBeTruthy();
    expect(card(OVER).getByLabelText("Result")).toHaveProperty("value", "lost");
    expect(card(PACKERS).getByLabelText("Result")).toHaveProperty("value", "won");
    expect(card(OVER).getByLabelText("Reason")).toHaveProperty("value", "");
    expect(card(OVER).queryByLabelText("Paid back")).toBeNull();
    fireEvent.click(card(OVER).getByRole("button", { name: "Keep it" }));
    expect(card(OVER).queryByLabelText("Result")).toBeNull();
    expect(asked).toEqual(["/api/bets"]);
  });

  it("sends the bet as the page showed it with the reason, says what the service said and reloads", async () => {
    const answers: Record<string, unknown> = { "/api/bets": betsPage, "POST /api/bets/2/settle": resettled };
    const asked = await openLog(answers);
    answers["/api/bets"] = withBet(2, {
      version: "77aa88bb99cc00dd",
      settled: { result: "won", payout: null },
      item: item(OVER, "Placed Sun Dec 13. Stake $20.00. Won $18.18."),
    });

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Result"), { target: { value: "won" } });
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "picked the wrong result" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));

    const said = await screen.findByText("Settled bet #2 again as won, in place of lost: Over 44.5 -110 at FanDuel, $20.00");
    expect(said.closest("[role=status]")?.textContent).toContain("It won $18.18. Before, it lost $20.00.");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/2/settle", "/api/bets"]);
    expect(sent(1)).toEqual({ version: "2b9e7d10a4c3f856", result: "won", reason: "picked the wrong result" });
    // Once the page shows the bet as it is now, its result can be changed again, from there.
    fireEvent.click(await card(OVER).findByRole("button", { name: "Change result of bet 2" }));
    expect(card(OVER).getByLabelText("Result")).toHaveProperty("value", "won");
    expect(card(OVER).getByLabelText("Reason")).toHaveProperty("value", "");
  });

  it("leaves a bet whose result was changed here out of the open bets", async () => {
    const answers: Record<string, unknown> = { "/api/bets": betsPage, "POST /api/bets/2/settle": resettled };
    await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "picked the wrong result" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));
    await screen.findByText("It won $18.18. Before, it lost $20.00.");
    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(screen.queryByRole("heading", { name: OVER })).toBeNull();
    expect(screen.getByRole("heading", { name: COWBOYS })).toBeTruthy();
  });

  it("starts a cash-out from what the book paid back, and keeps what a result left alone was paid", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": {
        ...betsPage,
        bets: betsPage.bets.map((bet): BetItem => {
          if (bet.id === 2) return { ...bet, settled: { result: "cash_out", payout: 12.5 } };
          if (bet.id === 1) return { ...bet, settled: { result: "won", payout: 4 } };
          return bet;
        }),
      },
      "POST /api/bets/2/settle": resettled,
      "POST /api/bets/1/settle": resettled,
    };
    await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    expect(card(OVER).getByLabelText("Paid back")).toHaveProperty("value", "12.5");
    fireEvent.change(card(OVER).getByLabelText("Paid back"), { target: { value: "15" } });
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "typed it wrong" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));
    await waitFor(() => {
      expect(bodiesSent()).toHaveLength(3);
    });
    // A won bet paid less than its odds, as in a dead heat, keeps that while it stays won.
    fireEvent.click(card(PACKERS).getByRole("button", { name: "Change result of bet 1" }));
    fireEvent.change(card(PACKERS).getByLabelText("Reason"), { target: { value: "checked it" } });
    fireEvent.click(card(PACKERS).getByRole("button", { name: "Change it" }));
    await waitFor(() => {
      expect(bodiesSent()).toHaveLength(5);
    });

    expect(sent(1)).toEqual({ version: "2b9e7d10a4c3f856", result: "cash_out", payout: 15, reason: "typed it wrong" });
    expect(sent(3)).toEqual({ version: "10d4e8b2f7a9c635", result: "won", payout: 4, reason: "checked it" });
  });

  it("leaves out what a won bet was paid once it is changed to another result", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": withBet(1, { settled: { result: "won", payout: 4 } }),
      "POST /api/bets/1/settle": resettled,
    };
    await openLog(answers);

    fireEvent.click(card(PACKERS).getByRole("button", { name: "Change result of bet 1" }));
    fireEvent.change(card(PACKERS).getByLabelText("Result"), { target: { value: "lost" } });
    fireEvent.change(card(PACKERS).getByLabelText("Reason"), { target: { value: "it lost" } });
    fireEvent.click(card(PACKERS).getByRole("button", { name: "Change it" }));
    await screen.findByText("It won $18.18. Before, it lost $20.00.");

    expect(sent(1)).toEqual({ version: "10d4e8b2f7a9c635", result: "lost", reason: "it lost" });
  });

  it("says why in the service's words when it is refused, and keeps what was picked and typed", async () => {
    const blank = "Give the reason bet #2's result is changed, such as picked the wrong result. It is kept with the bet's earlier row.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/settle": new Refusal(409, blank),
    };
    const asked = await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Result"), { target: { value: "push" } });
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "   " } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));

    expect((await card(OVER).findByRole("alert")).textContent).toBe(blank);
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/settle", "/api/bets"]);
    });
    expect(card(OVER).getByLabelText("Result")).toHaveProperty("value", "push");
    expect(card(OVER).getByLabelText("Reason")).toHaveProperty("value", "   ");
    expect(card(OVER).getByRole("button", { name: "Change it" })).toHaveProperty("disabled", false);
    // Keep it closes the form and what the service said with it.
    fireEvent.click(card(OVER).getByRole("button", { name: "Keep it" }));
    expect(card(OVER).queryByRole("alert")).toBeNull();
  });

  it("offers nothing more under the bet when the log cannot be read again", async () => {
    const answers: Record<string, unknown> = { "/api/bets": betsPage, "POST /api/bets/2/settle": resettled };
    const asked = await openLog(answers);
    answers["/api/bets"] = new Refusal(503, "The service is not answering.");

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "picked the wrong result" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));

    expect(await screen.findByText("It won $18.18. Before, it lost $20.00.")).toBeTruthy();
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/settle", "/api/bets"]);
    });
    // The page still shows bet 2 as it was last read, but no longer offers to change it.
    expect(card(OVER).queryByRole("button", { name: "Change result of bet 2" })).toBeNull();
    expect(card(OVER).queryByLabelText("Result")).toBeNull();
    expect(card(PACKERS).getByRole("button", { name: "Change result of bet 1" })).toBeTruthy();
  });

  it("offers it again once the page is read again, when nothing was changed", async () => {
    const already = "Bet #2 has settled as lost already: Over 44.5 -110 at FanDuel, $20.00";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/settle": { lines: [item(already)] },
    };
    const asked = await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));

    expect(await card(OVER).findByText(already)).toBeTruthy();
    expect(sent(1)).toEqual({ version: "2b9e7d10a4c3f856", result: "lost", reason: "" });
    // The log read again shows bet 2 as it was, with the same version, since nothing changed.
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/settle", "/api/bets"]);
    });
    fireEvent.click(await card(OVER).findByRole("button", { name: "Change result of bet 2" }));
    expect(card(OVER).getByLabelText("Result")).toHaveProperty("value", "lost");
  });

  it("says so above the list when the bet was removed elsewhere before its result was changed", async () => {
    const elsewhere =
      'Bet #2 was removed from the log on Sun Dec 13, 4:20 PM EST: "from the command line". ' +
      "Its whole row is kept in bets.history.csv.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/settle": new Refusal(409, elsewhere),
    };
    await openLog(answers);
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 2 bets",
      bets: betsPage.bets.filter((bet) => bet.id !== 2),
    };

    fireEvent.click(card(OVER).getByRole("button", { name: "Change result of bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Result"), { target: { value: "won" } });
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "picked the wrong result" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Change it" }));

    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: OVER })).toBeNull();
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([elsewhere]);
  });
});
