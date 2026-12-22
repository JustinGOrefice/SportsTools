import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { betsPage, item } from "./fixtures";
import { links } from "./router";
import { bodiesSent, open, Refusal, serve } from "./testing";
import type { BetChanged, BetsPage } from "./types";

const OVER = "2. Over 44.5 -110 at FanDuel";
const COWBOYS = "3. Dallas Cowboys +3.5 -105 at DraftKings";

const removed: BetChanged = {
  lines: [
    item("Removed bet #2 from the log:"),
    item(
      "#2 lost -$20.00: Over 44.5 -110 at FanDuel, $20.00",
      "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. Placed Sun Dec 13, 11:00 AM EST.",
    ),
    item("It no longer counts in the report or in 2026's summary."),
    item('Its whole row is kept in bets.history.csv, with when it was removed and why: "logged twice".'),
  ],
};

const LOGGED = "Logged bet #4: Dallas Cowboys moneyline +180 at FanDuel, $10.00";
const logged: BetChanged = { lines: [item(LOGGED)] };

/** The log once bet 2 has gone from it. */
const withoutTheOver: BetsPage = {
  ...betsPage,
  heading: "Bet log: 2 bets",
  bets: betsPage.bets.filter((bet) => bet.id !== 2),
};

function card(title: string) {
  const found = screen.getByRole("heading", { name: title }).closest("section");
  if (found === null) throw new Error("each bet has a card");
  return within(found);
}

function sent(index: number): unknown {
  return JSON.parse(bodiesSent()[index] as string);
}

async function openLog(answers: Record<string, unknown>, heading = "Bet log: 3 bets") {
  const asked = serve(answers);
  open(links.bets);
  await screen.findByRole("heading", { name: heading });
  return asked;
}

describe("removing a bet", () => {
  it("is offered under every bet, open or settled", async () => {
    await openLog({ "/api/bets": betsPage });

    for (const [id, title] of [
      [3, COWBOYS],
      [2, OVER],
      [1, "1. Green Bay Packers moneyline +130 at FanDuel"],
    ] as const) {
      expect(card(title).getByRole("button", { name: `Remove bet ${String(id)}` })).toBeTruthy();
    }
  });

  it("asks why first, then sends the bet as the page showed it and says what was removed", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/remove": removed,
    };
    const asked = await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Remove bet 2" }));
    expect(card(OVER).getByText("Remove bet 2 from the log?")).toBeTruthy();
    // Nothing goes until it is confirmed.
    expect(asked).toEqual(["/api/bets"]);
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "logged twice" } });
    answers["/api/bets"] = withoutTheOver;
    fireEvent.click(card(OVER).getByRole("button", { name: "Remove it" }));

    const said = await screen.findByText("Removed bet #2 from the log:");
    expect(said.closest("[role=status]")?.textContent).toContain(
      'Its whole row is kept in bets.history.csv, with when it was removed and why: "logged twice".',
    );
    expect(asked).toEqual(["/api/bets", "POST /api/bets/2/remove", "/api/bets"]);
    expect(sent(1)).toEqual({ version: "2b9e7d10a4c3f856", reason: "logged twice" });
    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Remove bet 2" })).toBeNull();
  });

  it("offers nothing more under a removed bet when the log cannot be read again", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/remove": removed,
    };
    const asked = await openLog(answers);
    answers["/api/bets"] = new Refusal(503, "The service is not answering.");

    fireEvent.click(card(OVER).getByRole("button", { name: "Remove bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Remove it" }));

    expect(await screen.findByText("Removed bet #2 from the log:")).toBeTruthy();
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/remove", "/api/bets"]);
    });
    // The page still shows bet 2 as it was last read, but no longer offers to remove it.
    expect(card(OVER).queryByText("Remove bet 2 from the log?")).toBeNull();
    for (const name of ["Removing…", "Remove it", "Keep it", "Remove bet 2"]) {
      expect(card(OVER).queryByRole("button", { name })).toBeNull();
    }
    expect(card(COWBOYS).getByRole("button", { name: "Remove bet 3" })).toBeTruthy();
  });

  it("offers no form under an open bet removed when the log cannot be read again", async () => {
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/remove": { lines: [item("Removed bet #3 from the log:")] },
    };
    const asked = await openLog(answers);
    answers["/api/bets"] = new Refusal(503, "The service is not answering.");
    expect(card(COWBOYS).getByRole("button", { name: "Settle bet 3" })).toBeTruthy();

    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Remove bet 3" }));
    fireEvent.change(card(COWBOYS).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Remove it" }));

    expect(await screen.findByText("Removed bet #3 from the log:")).toBeTruthy();
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/3/remove", "/api/bets"]);
    });
    expect(card(COWBOYS).queryByRole("button", { name: "Settle bet 3" })).toBeNull();
    expect(card(COWBOYS).queryByRole("button", { name: "Remove bet 3" })).toBeNull();
  });

  it("says so above the list when the bet was removed elsewhere before the button was pressed", async () => {
    const elsewhere =
      'Bet #2 was removed from the log on Sun Dec 13, 4:20 PM EST: "from the command line". ' +
      "Its whole row is kept in bets.history.csv.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/remove": new Refusal(409, elsewhere),
    };
    const asked = await openLog(answers);
    answers["/api/bets"] = withoutTheOver;

    fireEvent.click(card(OVER).getByRole("button", { name: "Remove bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Remove it" }));

    expect(await screen.findByRole("heading", { name: "Bet log: 2 bets" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "POST /api/bets/2/remove", "/api/bets"]);
    expect(screen.queryByRole("heading", { name: OVER })).toBeNull();
    const alerts = screen.getAllByRole("alert");
    expect(alerts.map((alert) => alert.textContent)).toEqual([elsewhere]);
  });

  it("says a refusal once, under the bet, while the log still holds it", async () => {
    const busy = "The bet log is being changed elsewhere, and was still busy after 10 seconds.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/2/remove": new Refusal(409, busy),
    };
    const asked = await openLog(answers);

    fireEvent.click(card(OVER).getByRole("button", { name: "Remove bet 2" }));
    fireEvent.change(card(OVER).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(OVER).getByRole("button", { name: "Remove it" }));

    expect((await card(OVER).findByRole("alert")).textContent).toBe(busy);
    await waitFor(() => {
      expect(asked).toEqual(["/api/bets", "POST /api/bets/2/remove", "/api/bets"]);
    });
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("keeps it when asked to", async () => {
    const asked = await openLog({ "/api/bets": betsPage });

    fireEvent.click(screen.getByRole("button", { name: "Remove bet 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));

    expect(screen.queryByText("Remove bet 1 from the log?")).toBeNull();
    expect(screen.getByRole("button", { name: "Remove bet 1" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets"]);
  });

  it("says why in the service's words when it is refused, and shows the bet as it is now", async () => {
    const changed =
      "Bet #3 changed after the page showed it, so it was not removed. It now shows as it is: " +
      "remove it again if it should still go.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/remove": new Refusal(409, changed),
    };
    const asked = await openLog(answers);
    // Bet 3 settled from the command line after the page loaded.
    const [cowboys, ...rest] = betsPage.bets;
    if (cowboys === undefined) throw new Error("the fixture has bet 3 first");
    answers["/api/bets"] = {
      ...betsPage,
      bets: [
        {
          ...cowboys,
          version: "9f0e1d2c3b4a5968",
          open: false,
          settled: { result: "lost", payout: null },
          item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
        },
        ...rest,
      ],
    };

    fireEvent.click(screen.getByRole("button", { name: "Remove bet 3" }));
    fireEvent.change(card(COWBOYS).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Remove it" }));

    expect((await card(COWBOYS).findByRole("alert")).textContent).toBe(changed);
    expect(await card(COWBOYS).findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "POST /api/bets/3/remove", "/api/bets"]);
    // The question stays, with the reason typed, and a second press sends the bet as it is now.
    expect(card(COWBOYS).queryByRole("button", { name: "Settle bet 3" })).toBeNull();
    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Remove it" }));
    await waitFor(() => {
      expect(asked).toHaveLength(5);
    });
    expect(sent(1)).toEqual({ version: "c3a1f0e29b7d4a65", reason: "logged twice" });
    expect(sent(3)).toEqual({ version: "9f0e1d2c3b4a5968", reason: "logged twice" });
  });

  it("keeps an open bet among the open bets, with the refusal under it, once it shows as settled", async () => {
    const changed =
      "Bet #3 changed after the page showed it, so it was not removed. It now shows as it is: " +
      "remove it again if it should still go.";
    const answers: Record<string, unknown> = {
      "/api/bets": betsPage,
      "POST /api/bets/3/remove": new Refusal(409, changed),
    };
    await openLog(answers);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    // Bet 3 settled from the command line after the page loaded.
    answers["/api/bets"] = {
      ...betsPage,
      bets: betsPage.bets.map((bet) =>
        bet.id === 3
          ? {
              ...bet,
              version: "9f0e1d2c3b4a5968",
              open: false,
              settled: { result: "lost", payout: null },
              item: item(COWBOYS, "Placed Thu Dec 17. Stake $10.00. Lost."),
            }
          : bet,
      ),
    };

    fireEvent.click(screen.getByRole("button", { name: "Remove bet 3" }));
    fireEvent.change(card(COWBOYS).getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(card(COWBOYS).getByRole("button", { name: "Remove it" }));

    expect(await card(COWBOYS).findByText("Placed Thu Dec 17. Stake $10.00. Lost.")).toBeTruthy();
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([changed]);
    expect(card(COWBOYS).getByLabelText("Reason")).toHaveProperty("value", "logged twice");
  });

  it("keeps what it said once the last bet has gone, until a bet is added", async () => {
    const onlyTheOver = betsPage.bets.filter((bet) => bet.id === 2);
    const answers: Record<string, unknown> = {
      "/api/bets": { ...betsPage, heading: "Bet log: 1 bet", bets: onlyTheOver },
      "POST /api/bets/2/remove": removed,
      "POST /api/bets": logged,
    };
    await openLog(answers, "Bet log: 1 bet");
    answers["/api/bets"] = {
      ...betsPage,
      heading: "Bet log: 0 bets",
      sections: [],
      open: null,
      bets: [],
    };

    fireEvent.click(screen.getByRole("button", { name: "Remove bet 2" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "logged twice" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove it" }));

    expect(await screen.findByRole("heading", { name: "Bet log: 0 bets" })).toBeTruthy();
    expect(screen.getByText("Removed bet #2 from the log:")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Bets" })).toBeNull();

    const boxes: [string, string][] = [
      ["Team", "chiefs"],
      ["Pick", "cowboys"],
      ["Odds", "+180"],
      ["Stake", "10"],
    ];
    for (const [label, value] of boxes) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Log this bet" }));

    expect(await screen.findByText(LOGGED)).toBeTruthy();
    expect(screen.queryByText("Removed bet #2 from the log:")).toBeNull();
  });
});
