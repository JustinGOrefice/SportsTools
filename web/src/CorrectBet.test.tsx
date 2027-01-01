import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { betDetails, betsPage, item } from "./fixtures";
import { links } from "./router";
import { bodiesSent, open, Refusal, serve } from "./testing";
import type { BetChanged, BetDetails, BetItem, BetsPage } from "./types";

const COWBOYS = "3. Dallas Cowboys +3.5 -105 at DraftKings";
const OVER = "2. Over 44.5 -110 at FanDuel";
const PACKERS = "1. Green Bay Packers moneyline +130 at FanDuel";

/** Bet 3 once its odds and its stake are corrected. */
const CORRECTED = "3. Dallas Cowboys +3.5 -115 at DraftKings";

const corrected: BetChanged = {
  lines: [
    item(
      "Corrected bet #3: Dallas Cowboys +3.5 -115 at DraftKings, $12.50",
      "Odds: -115, in place of -105.",
      "Stake: $12.50, in place of $10.00.",
    ),
    item("Its earlier row is kept in bets.history.csv, with when it was changed."),
  ],
};

/** A player prop with every detail a bet can have. */
const PROP = betDetails({
  pick: "Over",
  player: "Quinn Backer",
  point: "250.5",
  odds: "-115",
  stake: "5.00",
  boost: "50",
  boost_cap: "25.00",
  bonus_bet: true,
  placed_day: "2026-12-10",
  placed_time: "16:00",
  note: "Made up",
  takes_player: true,
  takes_line: true,
});

/** The log with one bet as it is now, or with other details. */
function withBet(id: number, changes: Partial<BetItem>): BetsPage {
  return { ...betsPage, bets: betsPage.bets.map((bet) => (bet.id === id ? { ...bet, ...changes } : bet)) };
}

/** A bet's details in the made-up log, with some of them changed. */
function detailsOf(id: number, changes: Partial<BetDetails>): BetDetails {
  const bet = betsPage.bets.find((one) => one.id === id);
  if (bet === undefined) throw new Error("the fixture has the bet");
  return { ...bet.details, ...changes };
}

function card(title: string) {
  const found = screen.getByRole("heading", { name: title }).closest("section");
  if (found === null) throw new Error("each bet has a card");
  return within(found);
}

function type(title: string, label: string, value: string) {
  fireEvent.change(card(title).getByLabelText(label), { target: { value } });
}

function press(title: string, name: string) {
  fireEvent.click(card(title).getByRole("button", { name }));
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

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

/** Correct bet 3 with nothing but what `change` does in the form, and give what was sent. */
async function sentFor(details: BetDetails, change: () => void): Promise<unknown> {
  await openLog({ "/api/bets": withBet(3, { details }), "POST /api/bets/3/edit": corrected });
  press(COWBOYS, "Correct bet 3");
  change();
  press(COWBOYS, "Correct it");
  await screen.findByText(/^Corrected bet #3/);
  return sent(1);
}

const VERSION = { version: "c3a1f0e29b7d4a65" };

describe("correcting a bet", () => {
  it("is offered under every bet, open or settled, and asks nothing until opened", async () => {
    const asked = await openLog();

    for (const [id, title] of [
      [3, COWBOYS],
      [2, OVER],
      [1, PACKERS],
    ] as const) {
      expect(card(title).getByRole("button", { name: `Correct bet ${String(id)}` })).toBeTruthy();
      expect(card(title).queryByLabelText("Odds")).toBeNull();
    }
    expect(asked).toEqual(["/api/bets"]);
  });

  it("starts from the bet as the log has it, in the boxes the Add a bet form names", async () => {
    const asked = await openLog({ "/api/bets": withBet(3, { details: PROP }) });

    press(COWBOYS, "Correct bet 3");

    const form = card(COWBOYS).getByText("Correct bet 3", { selector: "p" }).closest("form");
    const labels = [...(form?.querySelectorAll("label") ?? [])].map((label) => label.textContent.trim());
    expect(labels).toEqual([
      "Book",
      "Player",
      "Pick",
      "Line",
      "Odds",
      "Stake",
      "The stake was a bonus bet",
      "Profit boost, in percent",
      "Boost cap, in dollars",
      "Day placed",
      "Time placed",
      "Note",
      "Reason",
    ]);
    const boxes: [string, string][] = [
      ["Book", "fanduel"],
      ["Player", "Quinn Backer"],
      ["Pick", "Over"],
      ["Line", "250.5"],
      ["Odds", "-115"],
      ["Stake", "5.00"],
      ["Profit boost, in percent", "50"],
      ["Boost cap, in dollars", "25.00"],
      ["Day placed", "2026-12-10"],
      ["Time placed", "16:00"],
      ["Note", "Made up"],
      ["Reason", ""],
    ];
    for (const [label, value] of boxes) {
      expect(card(COWBOYS).getByLabelText(label)).toHaveProperty("value", value);
    }
    expect(card(COWBOYS).getByLabelText("The stake was a bonus bet")).toHaveProperty("checked", true);
    // The day and the time are boxes of their own: one box for both closes some phones' Chrome.
    expect(card(COWBOYS).getByLabelText("Day placed")).toHaveProperty("type", "date");
    expect(card(COWBOYS).getByLabelText("Time placed")).toHaveProperty("type", "time");
    expect(asked).toEqual(["/api/bets"]);
  });

  it("asks for a player and a line only where the bet's market can have one", async () => {
    await openLog();

    press(COWBOYS, "Correct bet 3");
    press(PACKERS, "Correct bet 1");

    expect(card(COWBOYS).getByLabelText("Line")).toHaveProperty("value", "+3.5");
    expect(card(COWBOYS).queryByLabelText("Player")).toBeNull();
    expect(card(PACKERS).queryByLabelText("Line")).toBeNull();
    expect(card(PACKERS).queryByLabelText("Player")).toBeNull();
  });

  it("says what a change does to the closing price read, in the service's words, when there is one", async () => {
    await openLog();
    const warning = /^Changing the book or pick clears its closing price/;

    press(OVER, "Correct bet 2");
    press(COWBOYS, "Correct bet 3");

    const said = card(OVER).getByText(warning);
    const button = card(OVER).getByRole("button", { name: "Correct it" });
    expect(said.compareDocumentPosition(button)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(card(COWBOYS).queryByText(warning)).toBeNull();
  });

  it("sends only what was changed, says what the service said and starts again from the bet as it is", async () => {
    const answers: Record<string, unknown> = { "POST /api/bets/3/edit": corrected };
    const asked = await openLog(answers);
    answers["/api/bets"] = withBet(3, {
      version: "77aa88bb99cc00dd",
      item: item(CORRECTED, "Placed Thu Dec 17. Stake $12.50. Open."),
      details: detailsOf(3, { odds: "-115", stake: "12.50" }),
    });

    press(COWBOYS, "Correct bet 3");
    type(COWBOYS, "Odds", " -115 ");
    type(COWBOYS, "Stake", "12.50");
    type(COWBOYS, "Reason", " typed it wrong ");
    press(COWBOYS, "Correct it");

    const said = await screen.findByText(/^Corrected bet #3/);
    expect(said.closest("[role=status]")?.textContent).toContain("Odds: -115, in place of -105.");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/3/edit", "/api/bets"]);
    // When it was placed is left out: the log has it to the second, and the boxes do not.
    expect(sent(1)).toEqual({ ...VERSION, odds: -115, stake: 12.5, reason: "typed it wrong" });
    await screen.findByRole("heading", { name: CORRECTED });
    fireEvent.click(await card(CORRECTED).findByRole("button", { name: "Correct bet 3" }));
    expect(card(CORRECTED).getByLabelText("Odds")).toHaveProperty("value", "-115");
    expect(card(CORRECTED).getByLabelText("Stake")).toHaveProperty("value", "12.50");
    expect(card(CORRECTED).getByLabelText("Reason")).toHaveProperty("value", "");
  });

  it("sends every box changed, each by the name of the option it is", async () => {
    const body = await sentFor(PROP, () => {
      type(COWBOYS, "Book", "draftkings");
      type(COWBOYS, "Player", " Rex Receiver ");
      type(COWBOYS, "Pick", "Under");
      type(COWBOYS, "Line", "60.5");
      type(COWBOYS, "Odds", "+120");
      type(COWBOYS, "Stake", "7");
      fireEvent.click(card(COWBOYS).getByLabelText("The stake was a bonus bet"));
      type(COWBOYS, "Profit boost, in percent", "25");
      type(COWBOYS, "Boost cap, in dollars", "10");
      type(COWBOYS, "Day placed", "2026-12-11");
      type(COWBOYS, "Time placed", "09:30");
      type(COWBOYS, "Note", " Checked ");
    });

    expect(body).toEqual({
      ...VERSION,
      book: "draftkings",
      player: "Rex Receiver",
      pick: "Under",
      point: 60.5,
      odds: 120,
      stake: 7,
      bonus_bet: false,
      boost: 25,
      boost_cap: 10,
      placed: "2026-12-11T09:30",
      note: "Checked",
    });
  });

  it.each(["betmgm", "fanatics"] as const)(
    "keeps a bet at %s there when another box changes",
    async (book) => {
      const same = await sentFor(betDetails({ book }), () => {
        expect(card(COWBOYS).getByLabelText("Book")).toHaveProperty("value", book);
        type(COWBOYS, "Odds", "+120");
      });
      expect(same).toEqual({ ...VERSION, odds: 120 });
    },
  );

  it.each(["betmgm", "fanatics"])("moves a bet to %s", async (book) => {
    const body = await sentFor(betDetails(), () => {
      type(COWBOYS, "Book", book);
    });

    expect(body).toEqual({ ...VERSION, book });
  });

  it("sends a box emptied as null, which clears it, and a note emptied as no words", async () => {
    const body = await sentFor(PROP, () => {
      for (const label of [
        "Player",
        "Pick",
        "Line",
        "Odds",
        "Stake",
        "Profit boost, in percent",
        "Boost cap, in dollars",
        "Day placed",
        "Time placed",
        "Note",
      ]) {
        type(COWBOYS, label, "");
      }
    });

    expect(body).toEqual({
      ...VERSION,
      player: null,
      pick: null,
      point: null,
      odds: null,
      stake: null,
      boost: null,
      boost_cap: null,
      placed: null,
      note: "",
    });
  });

  it.each([
    ["the day changed", "Day placed", "2026-12-16", "2026-12-16T19:42"],
    ["the time changed", "Time placed", "08:05", "2026-12-17T08:05"],
    ["the time emptied", "Time placed", "", "2026-12-17"],
    ["the day emptied", "Day placed", "", "19:42"],
  ])("sends when it was placed with %s", async (_, label, value, placed) => {
    const body = await sentFor(detailsOf(3, {}), () => {
      type(COWBOYS, label, value);
    });

    expect(body).toEqual({ ...VERSION, placed });
  });

  it("keeps the lines of a note of more than one", async () => {
    const note = "First line\nsecond line";

    const body = await sentFor(detailsOf(3, { note }), () => {
      // An input's box would run the lines together, and send them so.
      expect(card(COWBOYS).getByLabelText("Note")).toHaveProperty("value", note);
      type(COWBOYS, "Note", `${note}, checked`);
    });

    expect(body).toEqual({ ...VERSION, note: "First line\nsecond line, checked" });
  });

  it("sends that the stake was a bonus bet once the box is ticked, and nothing once it is put back", async () => {
    const body = await sentFor(detailsOf(3, {}), () => {
      fireEvent.click(card(COWBOYS).getByLabelText("The stake was a bonus bet"));
      type(COWBOYS, "Odds", "-120");
      type(COWBOYS, "Odds", "-105");
      // Spaces around what the bet has change nothing.
      type(COWBOYS, "Pick", " Dallas Cowboys ");
    });

    expect(body).toEqual({ ...VERSION, bonus_bet: true });
  });

  it("asks a settled bet for its reason, and an open one only if you want one kept", async () => {
    await openLog();

    press(OVER, "Correct bet 2");
    press(COWBOYS, "Correct bet 3");

    for (const [title, hint] of [
      [OVER, "Such as typed it wrong."],
      [COWBOYS, "Only if you want one kept, such as typed it wrong."],
    ] as const) {
      const described = card(title).getByLabelText("Reason").getAttribute("aria-describedby") ?? "";
      expect(document.getElementById(described)?.textContent).toBe(hint);
    }
  });

  it("sends a settled bet's reason left blank, says why it is refused and keeps what was typed", async () => {
    const blank =
      "Give the reason bet #2 is corrected, such as typed it wrong. It is kept with the bet's earlier row.";
    const asked = await openLog({ "POST /api/bets/2/edit": new Refusal(409, blank) });

    press(OVER, "Correct bet 2");
    type(OVER, "Stake", "twenty");
    type(OVER, "Reason", "   ");
    press(OVER, "Correct it");

    expect((await card(OVER).findByRole("alert")).textContent).toBe(blank);
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/edit", "/api/bets"]);
    });
    // A stake that is not a number goes as typed, so the service says what is wrong with it.
    expect(sent(1)).toEqual({ version: "2b9e7d10a4c3f856", stake: "twenty", reason: "" });
    expect(card(OVER).getByLabelText("Stake")).toHaveProperty("value", "twenty");
    expect(card(OVER).getByLabelText("Reason")).toHaveProperty("value", "   ");
    expect(card(OVER).getByRole("button", { name: "Correct it" })).toHaveProperty("disabled", false);
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("shows a bet changed since as it now is, but for the boxes typed in, and sends it from there", async () => {
    const changed =
      "Bet #3 changed after the page showed it, so it was not corrected. It now shows as it is: " +
      "correct it again if it should still change.";
    const answers: Record<string, unknown> = { "POST /api/bets/3/edit": new Refusal(409, changed) };
    const asked = await openLog(answers);
    // Bet 3's odds and stake were corrected, and it settled, from the command line.
    answers["/api/bets"] = withBet(3, {
      version: "9f0e1d2c3b4a5968",
      open: false,
      settled: { result: "lost", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $15.00. Lost."),
      details: detailsOf(3, { odds: "-110", stake: "15.00", placed_time: "20:00" }),
    });

    press(COWBOYS, "Correct bet 3");
    type(COWBOYS, "Stake", "12.50");
    type(COWBOYS, "Day placed", "2026-12-16");
    // Typed in, then put back as the bet had it, so it follows the bet.
    type(COWBOYS, "Odds", "-120");
    type(COWBOYS, "Odds", "-105");
    press(COWBOYS, "Correct it");

    expect((await card(COWBOYS).findByRole("alert")).textContent).toBe(changed);
    expect(await card(COWBOYS).findByText("Placed Thu Dec 17. Stake $15.00. Lost.")).toBeTruthy();
    expect(card(COWBOYS).getByLabelText("Odds")).toHaveProperty("value", "-110");
    expect(card(COWBOYS).getByLabelText("Time placed")).toHaveProperty("value", "20:00");
    expect(card(COWBOYS).getByLabelText("Stake")).toHaveProperty("value", "12.50");
    expect(card(COWBOYS).getByLabelText("Day placed")).toHaveProperty("value", "2026-12-16");
    press(COWBOYS, "Correct it");
    await waitFor(() => {
      expect(asked).toHaveLength(5);
    });
    expect(sent(1)).toEqual({ ...VERSION, stake: 12.5, placed: "2026-12-16T19:42" });
    // It shows as settled now, so its reason goes too, though it is blank.
    expect(sent(3)).toEqual({
      version: "9f0e1d2c3b4a5968",
      stake: 12.5,
      placed: "2026-12-16T20:00",
      reason: "",
    });
  });

  it("keeps the bet as it is when asked to, and forgets what was typed", async () => {
    const why = "The bet cannot be saved:\n  The odds are a number, such as -110 or +150.";
    const answers: Record<string, unknown> = { "POST /api/bets/3/edit": new Refusal(422, why) };
    await openLog(answers);

    press(COWBOYS, "Correct bet 3");
    type(COWBOYS, "Odds", "evens");
    type(COWBOYS, "Reason", "typed it wrong");
    press(COWBOYS, "Correct it");
    expect((await card(COWBOYS).findByRole("alert")).textContent).toBe(why);
    press(COWBOYS, "Keep it");

    expect(card(COWBOYS).queryByLabelText("Odds")).toBeNull();
    expect(card(COWBOYS).queryByRole("alert")).toBeNull();
    press(COWBOYS, "Correct bet 3");
    expect(card(COWBOYS).getByLabelText("Odds")).toHaveProperty("value", "-105");
    expect(card(COWBOYS).getByLabelText("Reason")).toHaveProperty("value", "");
  });

  it("sends the bet alone when nothing was changed, and is offered again once the page is read again", async () => {
    const nothing = "Nothing about bet #3 was changed: it has those details already.";
    const asked = await openLog({ "POST /api/bets/3/edit": { lines: [item(nothing)] } });

    press(COWBOYS, "Correct bet 3");
    press(COWBOYS, "Correct it");

    expect(await card(COWBOYS).findByText(nothing)).toBeTruthy();
    expect(sent(1)).toEqual(VERSION);
    // The log read again shows bet 3 as it was, with the same version.
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/3/edit", "/api/bets"]);
    });
    fireEvent.click(await card(COWBOYS).findByRole("button", { name: "Correct bet 3" }));
    expect(card(COWBOYS).getByLabelText("Odds")).toHaveProperty("value", "-105");
  });

  it("is not offered again under the bet when the log cannot be read again", async () => {
    const answers: Record<string, unknown> = { "POST /api/bets/3/edit": corrected };
    const asked = await openLog(answers);
    answers["/api/bets"] = new Refusal(503, "The service is not answering.");

    press(COWBOYS, "Correct bet 3");
    type(COWBOYS, "Odds", "-115");
    press(COWBOYS, "Correct it");

    expect(await screen.findByText(/^Corrected bet #3/)).toBeTruthy();
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/3/edit", "/api/bets"]);
    });
    // The page still shows bet 3 as it was last read, but no longer offers to correct it.
    for (const name of ["Correcting…", "Correct it", "Keep it", "Correct bet 3"]) {
      expect(card(COWBOYS).queryByRole("button", { name })).toBeNull();
    }
    expect(card(OVER).getByRole("button", { name: "Correct bet 2" })).toBeTruthy();
  });
});
