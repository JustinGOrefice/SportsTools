import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  bankrollPage,
  betDetails,
  betsPage,
  item,
  noBankrollPage,
  noBetsPage,
  summaryPage,
} from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";
import type { BetItem, BetsPage } from "./types";

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";

function titles(): (string | null)[] {
  const section = screen.getByRole("heading", { name: "Bets" }).closest("section");
  if (section === null) throw new Error("the bets have a section");
  return within(section)
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);
}

describe("the bet log", () => {
  it("shows the results, the open line and every bet, newest first", async () => {
    const asked = serve({ "/api/bets": betsPage });

    open(links.bets);

    expect(await screen.findByRole("heading", { name: "Bet log: 3 bets" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets"]);
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    expect(screen.getByText("Staked $30.00, returned $34.50, profit $4.50")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Closing-line value" })).toBeTruthy();
    expect(screen.getByText("1 bet is open, with $10.00 at stake.")).toBeTruthy();
    expect(titles()).toEqual([
      "3. Dallas Cowboys +3.5 -105 at DraftKings",
      "2. Over 44.5 -110 at FanDuel",
      "1. Green Bay Packers moneyline +130 at FanDuel",
    ]);
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Log" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe("page");
  });

  it("can show only the bets that are open", async () => {
    serve({ "/api/bets": betsPage });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(titles()).toEqual(["3. Dallas Cowboys +3.5 -105 at DraftKings"]);
    expect(screen.getByRole("button", { name: "Open" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "All" }));

    expect(titles()).toHaveLength(3);
  });

  it("says when no bet is open", async () => {
    serve({ "/api/bets": { ...betsPage, bets: betsPage.bets.filter((bet) => !bet.open) } });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });

    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(screen.getByText("No open bets.")).toBeTruthy();
  });

  it("says in the service's words when there is no log yet", async () => {
    serve({ "/api/bets": noBetsPage });

    open(links.bets);

    const notice = await screen.findByText(/^There is no bet log at bets\.csv yet\./);
    // The command it names is shown as code, without the backticks.
    expect(notice.querySelector("code")?.textContent).toBe("sportstools bets import");
    expect(notice.textContent).toBe(
      "There is no bet log at bets.csv yet. Add a bet here, which makes it, or import a file of " +
        "bets with sportstools bets import.",
    );
    expect(screen.queryByRole("heading", { name: "Bets" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    serve({ "/api/bets": new Refusal(403, "The betting pages are off on this address.") });

    open(links.bets);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The betting pages are off on this address.",
    );
  });
});

describe("a bet corrected from the log", () => {
  const COWBOYS = "3. Dallas Cowboys +3.5 -105 at DraftKings";
  const OVER = "2. Over 44.5 -110 at FanDuel";

  function card(title: string) {
    const found = screen.getByRole("heading", { name: title }).closest("section");
    if (found === null) throw new Error("each bet has a card");
    return within(found);
  }

  /** The log with one bet as it is now. */
  function withBet(id: number, changes: Partial<BetItem>): BetsPage {
    return { ...betsPage, bets: betsPage.bets.map((bet) => (bet.id === id ? { ...bet, ...changes } : bet)) };
  }

  async function openLog(answers: Record<string, unknown>) {
    const asked = serve(answers);
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });
    return asked;
  }

  /** Correct the stake of the bet under `title`, giving a reason. */
  function correct(title: string, id: number) {
    fireEvent.click(card(title).getByRole("button", { name: `Correct bet ${String(id)}` }));
    fireEvent.change(card(title).getByLabelText("Stake"), { target: { value: "12.50" } });
    fireEvent.change(card(title).getByLabelText("Reason"), { target: { value: "typed it wrong" } });
    fireEvent.click(card(title).getByRole("button", { name: "Correct it" }));
  }

  function correctedAs(id: number) {
    return { lines: [item(`Corrected bet #${String(id)}`, "Stake: $12.50.")] };
  }

  it("says so under an open bet and a settled one, with the bet's other forms still there", async () => {
    const spread = {
      open: true,
      match: { kind: "bet", line: false, player: false, leg: null, legs: null, sport: null } as const,
      name_player: true,
    };
    await openLog({
      "/api/bets": withBet(3, spread),
      "POST /api/bets/3/edit": correctedAs(3),
      "POST /api/bets/2/edit": correctedAs(2),
    });

    correct(COWBOYS, 3);
    correct(OVER, 2);

    expect((await card(COWBOYS).findByText("Corrected bet #3")).closest("[role=status]")).toBeTruthy();
    expect((await card(OVER).findByText("Corrected bet #2")).closest("[role=status]")).toBeTruthy();
    for (const [title, names] of [
      [COWBOYS, ["Match bet 3", "Name the player of bet 3", "Settle bet 3", "Remove bet 3"]],
      [OVER, ["Change result of bet 2", "Remove bet 2"]],
    ] as const) {
      for (const name of names) expect(card(title).getByRole("button", { name })).toBeTruthy();
    }
  });

  it("shows only the latest thing said of a bet, whichever form it came from", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/edit": correctedAs(3),
      "POST /api/bets/3/settle": { lines: [item("Settled bet #3 as won", "It won $11.90.")] },
    };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    correct(COWBOYS, 3);
    await card(COWBOYS).findByText("Corrected bet #3");
    answers["/api/bets"] = withBet(3, {
      version: "77aa88bb99cc00dd",
      open: false,
      settled: { result: "won", payout: null },
      details: betDetails({ stake: "12.50" }),
    });
    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Settle bet 3" }));

    await card(COWBOYS).findByText("Settled bet #3 as won");
    expect(card(COWBOYS).queryByText("Corrected bet #3")).toBeNull();

    await card(COWBOYS).findByRole("button", { name: "Change result of bet 3" });
    correct(COWBOYS, 3);

    await card(COWBOYS).findByText("Corrected bet #3");
    expect(card(COWBOYS).queryByText("Settled bet #3 as won")).toBeNull();
    expect(card(COWBOYS).getAllByRole("status")).toHaveLength(1);
  });

  it("keeps an open bet among the open bets, with the refusal under it, once it shows as settled", async () => {
    const changed =
      "Bet #3 changed after the page showed it, so it was not corrected. It now shows as it is: " +
      "correct it again if it should still change.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/edit": new Refusal(409, changed),
    };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    // Bet 3 settled from the command line after the page loaded.
    answers["/api/bets"] = withBet(3, {
      version: "9f0e1d2c3b4a5968",
      open: false,
      settled: { result: "lost", payout: null },
      item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
    });

    correct(COWBOYS, 3);

    expect(await card(COWBOYS).findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    expect(titles()).toEqual([COWBOYS]);
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([changed]);
    expect(card(COWBOYS).getByLabelText("Stake")).toHaveProperty("value", "12.50");
  });

  it("says so above the list when the bet was removed elsewhere before it was corrected", async () => {
    const elsewhere =
      'Bet #2 was removed from the log on Sun Dec 13, 4:20 PM EST: "from the command line". ' +
      "Its whole row is kept in bets.history.csv.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/edit": new Refusal(409, elsewhere),
    };
    await openLog(answers);
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 2 bets",
      bets: betsPage.bets.filter((bet) => bet.id !== 2),
    };

    correct(OVER, 2);

    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: OVER })).toBeNull();
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([elsewhere]);
  });
});

describe("the bankroll", () => {
  it("shows where the bankroll stands against its limits", async () => {
    const asked = serve({ "/api/bets": betsPage, "/api/bets/bankroll": bankrollPage });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });

    follow(links.bankroll);

    expect(await screen.findByText("Loss limit: $100.00 a month, $100.00 left")).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "/api/bets/bankroll"]);
    expect(screen.getByRole("heading", { level: 1, name: "Bankroll" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Limits" })).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Bankroll" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe("page");
  });

  it("says in the service's words when no rules are set", async () => {
    serve({ "/api/bets/bankroll": noBankrollPage });

    open(links.bankroll);

    expect(await screen.findByText(/^There is no bankroll file yet\./)).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });
});

describe("a year's results", () => {
  it("shows the year the service picks when the address names none", async () => {
    const asked = serve({ "/api/bets/summary": summaryPage });

    open(links.year());

    expect(await screen.findByRole("heading", { name: "Betting results for 2026" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets/summary"]);
    expect(screen.getByText("Made-up figures for your own records, not tax advice.")).toBeTruthy();
    expect(screen.getByLabelText("Year")).toHaveProperty("value", "2026");
    expect(screen.getByRole("heading", { name: "By book" })).toBeTruthy();
    expect(screen.getByText("2 bets, net -$7.00")).toBeTruthy();
    expect(screen.getByText("1 bet is still open and is not counted.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Year" }).getAttribute("aria-current")).toBe("page");
  });

  it("asks for the year that is picked", async () => {
    const asked = serve({
      "/api/bets/summary": summaryPage,
      "/api/bets/summary?year=2025": {
        ...summaryPage,
        year: 2025,
        title: ["Betting results for 2025"],
      },
    });
    open(links.year());

    fireEvent.change(await screen.findByLabelText("Year"), { target: { value: "2025" } });

    expect(await screen.findByRole("heading", { name: "Betting results for 2025" })).toBeTruthy();
    expect(window.location.hash).toBe("#/bets/year/2025");
    expect(asked).toEqual(["/api/bets/summary", "/api/bets/summary?year=2025"]);
    expect(screen.getByLabelText("Year")).toHaveProperty("value", "2025");
  });

  it("lists the year shown even when the log holds no bet from it", async () => {
    serve({
      "/api/bets/summary?year=2024": { ...summaryPage, year: 2024, title: [], sections: [] },
    });

    open(links.year(2024));

    const picker = await screen.findByLabelText("Year");
    expect(within(picker).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "2024",
      "2025",
      "2026",
    ]);
    expect(screen.getByRole("heading", { level: 1, name: "The year's results" })).toBeTruthy();
  });

  it("offers the way back from a year the service cannot show", async () => {
    serve({ "/api/bets/summary?year=1999": new Refusal(404, "The log holds no bets from 1999.") });

    open(links.year(1999));

    expect((await screen.findByRole("alert")).textContent).toBe("The log holds no bets from 1999.");
    expect(screen.getByRole("link", { name: "Show this year" }).getAttribute("href")).toBe(
      "#/bets/year",
    );
  });
});
