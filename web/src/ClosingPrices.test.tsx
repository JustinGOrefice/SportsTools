import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { betsPage, item } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, open, Refusal, serve } from "./testing";
import type { BetChanged, BetsPage, Closing } from "./types";

const DUE: Closing = {
  lines: [
    "Kicking off in the next 60 minutes: bet #3.",
    "Prices come from The Odds API, which reported 480 credits left this month at Sun Dec 20, 12:30 PM EST.",
  ],
  can_read: true,
  main: true,
  credits: 2,
  props: false,
  prop_credits: 0,
};

const read: BetChanged = {
  lines: [
    item("Closing prices at Sun Dec 20, 12:30 PM EST"),
    item(
      "#3 Dallas Cowboys +3.5 -105 at DraftKings, $10.00",
      "Dallas Cowboys at Kansas City Chiefs",
      "Closing line: +3.5 at -110, seen 30 min before kickoff. Your price pays 2.3% more.",
    ),
  ],
};

function log(closing: Closing | null): BetsPage {
  return { ...betsPage, closing };
}

// What the Correct bet form says of bet #3, an open main spread, once a price is read for it.
const AT_STAKE =
  "Changing the book or pick clears its closing price, which can be read again until the game " +
  "kicks off. Correcting the line keeps it, since the book lists one closing line for each side " +
  "of a main spread or total.";

/** The log with a closing price read for bet #3, which correcting it could clear. */
function priced(closing: Closing | null): BetsPage {
  const page = log(closing);
  const bets = page.bets.map((bet) =>
    bet.id === 3 ? { ...bet, details: { ...bet.details, closing: AT_STAKE } } : bet,
  );
  return { ...page, bets };
}

function prices() {
  return within(screen.getByRole("region", { name: "Closing prices" }));
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

async function openLog(closing: Closing | null, answers: Record<string, unknown> = {}) {
  const table: Record<string, unknown> = { "/api/bets": log(closing), ...answers };
  const asked = serve(table);
  open(links.bets);
  await screen.findByRole("heading", { name: "Bet log: 3 bets" });
  return { asked, table };
}

describe("the closing prices on the Bets page", () => {
  it("say what is due and what a read costs, and read nothing until the button is pressed", async () => {
    const { asked } = await openLog(DUE);

    expect(prices().getByText("Kicking off in the next 60 minutes: bet #3.")).toBeTruthy();
    expect(prices().getByText(/^Prices come from The Odds API/)).toBeTruthy();
    expect(prices().getByRole("button", { name: "Read closing prices (2 credits)" })).toBeTruthy();
    // No prop or alternate line is due, so there is no read of them to offer.
    expect(prices().queryByRole("button", { name: /Read all closing prices/ })).toBeNull();
    expect(asked).toEqual(["/api/bets"]);
  });

  it("are read with the button, which shows what the service said and reloads the log", async () => {
    const { asked, table } = await openLog(DUE, { "POST /api/bets/close": read });
    table["/api/bets"] = log({ ...DUE, credits: 0 });

    fireEvent.click(prices().getByRole("button", { name: "Read closing prices (2 credits)" }));

    const said = await prices().findByRole("status");
    expect(said.textContent).toContain("Closing line: +3.5 at -110");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/close", "/api/bets"]);
    expect(sent(1)).toEqual({ props: false });
    // Read again within ten minutes, the same prices are reused for nothing.
    expect(await prices().findByRole("button", { name: "Read closing prices" })).toBeTruthy();
  });

  it.each([
    ["are read", read, "status"],
    ["may have been read, the answer being lost", AWAY, "alert"],
  ])("take away what an open bet was told of how to get one, once they %s, and no more", async (_, answer, role) => {
    const told: BetChanged = {
      lines: [
        item("Corrected bet #3: Kansas City Chiefs -3.5 -105 at DraftKings, $10.00"),
        item(
          "Its closing price was cleared, since it was read for the bet as it was. Press Read " +
            "closing prices within an hour of kickoff to read its closing price.",
        ),
      ],
    };
    const settled: BetChanged = { lines: [item("Corrected bet #2: Over 44.5 -110 at FanDuel, $11.00")] };
    // Only a bet the page shows with a closing price can have one cleared.
    const { table } = await openLog(DUE, {
      "/api/bets": priced(DUE),
      "POST /api/bets/3/edit": told,
      "POST /api/bets/2/edit": settled,
      "POST /api/bets/close": answer,
    });
    fireEvent.click(screen.getByRole("button", { name: "Correct bet 3" }));
    expect(screen.getByText(AT_STAKE)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Correct it" }));
    await screen.findByText(/^Corrected bet #3/);
    fireEvent.click(screen.getByRole("button", { name: "Correct bet 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Correct it" }));
    await screen.findByText(/^Corrected bet #2/);

    table["/api/bets"] = priced({ ...DUE, credits: 0 });
    fireEvent.click(prices().getByRole("button", { name: "Read closing prices (2 credits)" }));

    await prices().findByRole(role);
    expect(screen.queryByText(/^Its closing price was cleared/)).toBeNull();
    expect(screen.queryByText(/^Corrected bet #3/)).toBeNull();
    // A settled bet gets no closing price, so what was said of it still holds.
    expect(screen.getByText(/^Corrected bet #2/)).toBeTruthy();
  });

  it("leave what an open bet was told of how to get one when the read is refused", async () => {
    const told = "Its closing price was cleared, since it was read for the bet as it was.";
    await openLog(DUE, {
      "/api/bets": priced(DUE),
      "POST /api/bets/3/edit": { lines: [item(told)] },
      "POST /api/bets/close": new Refusal(429, "The Odds API quota for this month is used up"),
    });
    fireEvent.click(screen.getByRole("button", { name: "Correct bet 3" }));
    fireEvent.click(screen.getByRole("button", { name: "Correct it" }));
    await screen.findByText(told);

    fireEvent.click(prices().getByRole("button", { name: "Read closing prices (2 credits)" }));

    await prices().findByRole("alert");
    expect(screen.getByText(told)).toBeTruthy();
  });

  it("offer the player props apart, counting the rest in what they could cost", async () => {
    const both: Closing = { ...DUE, props: true, prop_credits: 3 };
    const { asked } = await openLog(both, { "POST /api/bets/close": read });

    fireEvent.click(prices().getByRole("button", { name: "Read all closing prices (up to 5 credits)" }));

    await prices().findByRole("status");
    expect(asked).toEqual(["/api/bets", "POST /api/bets/close", "/api/bets"]);
    expect(sent(1)).toEqual({ props: true });
  });

  it("offer only the props when only props are due", async () => {
    await openLog({ ...DUE, main: false, credits: 0, props: true, prop_credits: 1 });

    expect(prices().getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Read all closing prices (up to 1 credit)",
    ]);
  });

  it("cannot be read without a key, and say why in the service's words", async () => {
    const why = "No API key for The Odds API is set, so prices cannot be read.";
    await openLog({ ...DUE, lines: [DUE.lines[0] ?? "", why], can_read: false });

    expect(prices().getByText(why)).toBeTruthy();
    expect(prices().getByRole("button", { name: "Read closing prices (2 credits)" })).toHaveProperty(
      "disabled",
      true,
    );
  });

  it("say when the next game kicks off, with no button, while none is due", async () => {
    await openLog(betsPage.closing);

    expect(prices().getByText(/^No open bet that can get a closing price kicks off in the next 60 minutes\./)).toBeTruthy();
    expect(prices().queryByRole("button")).toBeNull();
  });

  it("are left out when no open bet can be given one", async () => {
    await openLog(null);

    expect(screen.queryByRole("region", { name: "Closing prices" })).toBeNull();
  });

  it("say why in the service's words when a read fails, and keep the log as it was", async () => {
    const why = "The Odds API quota for this month is used up";
    const { asked } = await openLog(DUE, { "POST /api/bets/close": new Refusal(429, why) });

    fireEvent.click(prices().getByRole("button", { name: "Read closing prices (2 credits)" }));

    expect((await prices().findByRole("alert")).textContent).toBe(why);
    expect(asked).toEqual(["/api/bets", "POST /api/bets/close"]);
    expect(prices().getByRole("button", { name: "Read closing prices (2 credits)" })).toHaveProperty(
      "disabled",
      false,
    );
  });
});
