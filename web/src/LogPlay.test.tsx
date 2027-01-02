import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { playLogged, promosRead } from "./fixtures";
import { LogForm } from "./LogPlay";
import { links } from "./router";
import { AWAY, bodiesSent, follow, headersSent, held, open, Refusal, serve } from "./testing";
import type { BetChanged, Play, PromosPage } from "./types";

const LOG = "POST /api/promos/log";
const PLAY_BUTTON = "Log this bet: Dallas Cowboys moneyline at FanDuel";
const HEDGE_BUTTON = "Log the hedge: Kansas City Chiefs moneyline at DraftKings";

/** The page with its first promotion's bets changed. */
function withPlays(change: (play: Play) => Partial<Play>): PromosPage {
  return { ...promosRead, plays: promosRead.plays.map((play) => ({ ...play, ...change(play) })) };
}

/** Open the page and the form under the first promotion's best play. */
async function openForm(button = PLAY_BUTTON) {
  open(links.promos);
  fireEvent.click(await screen.findByRole("button", { name: button }));
}

describe("logging a recommended bet", () => {
  it("puts a button under the play and another under its hedge", async () => {
    serve({ "/api/promos": promosRead });

    open(links.promos);

    const play = await screen.findByRole("button", { name: PLAY_BUTTON });
    expect(play.textContent).toBe("Log this bet");
    // Each is within its own line of the card, not at the card's foot.
    expect(play.closest("li")?.textContent).toMatch(/^Best play:/);
    const hedge = screen.getByRole("button", { name: HEDGE_BUTTON });
    expect(hedge.textContent).toBe("Log the hedge");
    expect(hedge.closest("li")?.textContent).toMatch(/^With a hedge, on the same bet:/);
    expect(screen.queryByLabelText("Odds")).toBeNull();
  });

  it("opens filled in with the report's odds and stake, and says it only records the bet", async () => {
    const asked = serve({ "/api/promos": promosRead });

    await openForm();

    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+150");
    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "25.00");
    expect(screen.getByText(/it places no bet and reaches no sportsbook\./)).toBeTruthy();
    // Whether the odds are those before a boost is for the service's words to say, not the hint.
    expect(screen.getByText("American odds, such as -110 or +150.")).toBeTruthy();
    expect(screen.getByText(/^It is logged with its 50% profit boost/)).toBeTruthy();
    // Opening the form asks the service for nothing.
    expect(asked).toEqual(["/api/promos"]);
  });

  it("logs the bet at the odds and the stake typed, once, and says what was logged", async () => {
    const asked = serve({ "/api/promos": promosRead, [LOG]: playLogged });
    await openForm();
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: " +145 " } });
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "20" } });

    const press = screen.getByRole("button", { name: "Log it" });
    fireEvent.click(press);
    // A second press while the first is on its way does nothing.
    expect(screen.getByRole("button", { name: "Logging…" })).toHaveProperty("disabled", true);
    fireEvent.click(press);

    expect(await screen.findByText(/^Logged bet #5: Dallas Cowboys moneyline \+145/)).toBeTruthy();
    expect(asked).toEqual(["/api/promos", LOG]);
    expect(headersSent()[1]).toMatchObject({ "X-SportsTools": "1" });
    expect(JSON.parse(bodiesSent()[1] as string)).toEqual({
      promotion: "Sunday boost",
      version: "0123456789abcdef",
      odds: 145,
      stake: 20,
    });
    // The form goes once the bet is logged. The hedge can still be logged.
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    expect(screen.queryByRole("button", { name: PLAY_BUTTON })).toBeNull();
    expect(screen.getByRole("button", { name: HEDGE_BUTTON })).toBeTruthy();
  });

  it("logs the hedge from its own form", async () => {
    serve({ "/api/promos": promosRead, [LOG]: playLogged });
    await openForm(HEDGE_BUTTON);

    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    await screen.findByText(/^Logged bet #5/);
    expect(JSON.parse(bodiesSent()[1] as string)).toEqual({
      promotion: "Sunday boost",
      version: "fedcba9876543210",
      odds: -160,
      stake: 31.25,
    });
  });

  it("says why in the service's words when a bet is not logged, and keeps what was typed", async () => {
    serve({
      "/api/promos": promosRead,
      [LOG]: new Refusal(409, "This is no longer a bet the page recommends, so it was not logged."),
    });
    await openForm();
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+145" } });

    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/^This is no longer a bet/);
    expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+145");
    expect(screen.getByRole("button", { name: "Log it" })).toHaveProperty("disabled", false);
  });

  it("reads the page again when the answer was lost, and then says that the bet is in the log", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const answers: Record<string, unknown> = { "/api/promos": promosRead, [LOG]: AWAY };
      const asked = serve(answers);
      await openForm();
      fireEvent.change(screen.getByLabelText("Odds"), { target: { value: "+145" } });

      fireEvent.click(screen.getByRole("button", { name: "Log it" }));

      expect((await screen.findByRole("alert")).textContent).toMatch(
        /^This may have gone through\. Look before you try again\. The server was reached/,
      );
      expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+145");

      const IN_LOG = "It is in the bet log already, as bet #5.";
      answers["/api/promos"] = withPlays(({ kind }) => (kind === "play" ? { logged: IN_LOG } : {}));
      await act(() => vi.advanceTimersByTimeAsync(5000));

      expect(await screen.findByText(IN_LOG)).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
      expect(asked).toEqual(["/api/promos", LOG, "/api/promos"]);
    } finally {
      vi.useRealTimers();
    }
  });

  describe("when the page is read again by itself", () => {
    const OTHERS = { odds: "+120", stake: "28.10" };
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

    it("keeps the odds and the stake an open form showed, and logs those", async () => {
      const answers: Record<string, unknown> = {
        "/api/promos": promosRead,
        "POST /api/promos/prices": AWAY,
        [LOG]: playLogged,
      };
      const asked = serve(answers);
      open(links.promos);
      fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));
      await screen.findByRole("alert");
      fireEvent.click(screen.getByRole("button", { name: PLAY_BUTTON }));

      // The bet is placed at those figures, and then the new prices come.
      answers["/api/promos"] = withPlays(() => OTHERS);
      await wait(5);

      expect(asked.filter((each) => each === "/api/promos")).toHaveLength(2);
      expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+150");
      expect(screen.getByLabelText("Stake")).toHaveProperty("value", "25.00");
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByText(/^Logged bet #5/);
      expect(JSON.parse(bodiesSent()[asked.indexOf(LOG)] as string)).toMatchObject({ odds: 150, stake: 25 });

      // A form opened from here on starts from the new ones.
      fireEvent.click(screen.getByRole("button", { name: HEDGE_BUTTON }));
      expect(screen.getByLabelText("Odds")).toHaveProperty("value", "+120");
    });

    it("keeps what a lost form said when its bet is no longer listed", async () => {
      const answers: Record<string, unknown> = { "/api/promos": promosRead, [LOG]: AWAY };
      serve(answers);
      await openForm();
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      expect((await screen.findByRole("alert")).textContent).toMatch(LOST);

      answers["/api/promos"] = { ...promosRead, plays: [] };
      await wait(5);

      expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
      expect(screen.getByRole("alert").textContent).toMatch(
        /^Dallas Cowboys moneyline at FanDuel: This may have gone through\..* look for it on the Bets page\.$/,
      );
    });

    it("has nothing in doubt once a later press logged the bet", async () => {
      const answers: Record<string, unknown> = { "/api/promos": promosRead, [LOG]: AWAY };
      serve(answers);
      await openForm();
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByRole("alert");
      answers[LOG] = playLogged;
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByText(/^Logged bet #5/);

      answers["/api/promos"] = { ...promosRead, plays: [] };
      await wait(5);

      expect(screen.queryByText(/^Logged bet #5/)).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
    });

    /** Lose the answer of the form under the first promotion's best play. */
    async function lose(): Promise<Record<string, unknown>> {
      const answers: Record<string, unknown> = { "/api/promos": promosRead, [LOG]: AWAY };
      serve(answers);
      await openForm();
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      expect((await screen.findByRole("alert")).textContent).toMatch(LOST);
      return answers;
    }
    const KEPT = /^Dallas Cowboys moneyline at FanDuel: This may have gone through\. /;

    it("keeps it too when the bet is listed again and is not in the log", async () => {
      const answers = await lose();
      answers["/api/promos"] = { ...promosRead, plays: [] };
      await wait(5);

      answers["/api/promos"] = promosRead;
      await wait(5);

      expect(screen.getByRole("button", { name: PLAY_BUTTON })).toBeTruthy();
      const said = screen.getByRole("alert").textContent;
      expect(said).toMatch(KEPT);
      expect(said).toMatch(/\. Look for it on the Bets page\.$/);
    });

    it("keeps it when the best bet becomes the first bet of the hedge", async () => {
      const answers = await lose();
      const [play, hedge] = promosRead.plays;
      if (play === undefined || hedge === undefined) throw new Error("the page lists no hedge");
      const best = { ...play, bet: "Houston Texans moneyline at FanDuel", version: "1111111111111111" };
      answers["/api/promos"] = {
        ...promosRead,
        plays: [best, { ...play, kind: "first", line: hedge.line }, hedge],
      };
      await wait(5);

      expect(
        screen.getByRole("button", { name: "Log the first bet: Dallas Cowboys moneyline at FanDuel" }),
      ).toBeTruthy();
      expect(screen.getByRole("alert").textContent).toMatch(KEPT);
    });

    it("keeps it when the form of another bet is closed, and when that bet is logged", async () => {
      const answers = await lose();
      answers["/api/promos"] = { ...promosRead, plays: promosRead.plays.slice(1) };
      await wait(5);

      fireEvent.click(screen.getByRole("button", { name: HEDGE_BUTTON }));
      fireEvent.click(screen.getByRole("button", { name: "Not now" }));
      expect(screen.getByRole("alert").textContent).toMatch(KEPT);

      answers[LOG] = playLogged;
      fireEvent.click(screen.getByRole("button", { name: HEDGE_BUTTON }));
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByText(/^Logged bet #5/);
      expect(screen.getByRole("alert").textContent).toMatch(KEPT);
    });

    it("keeps one message for each bet in doubt, until that bet is in the log", async () => {
      const answers = await lose();
      fireEvent.click(screen.getByRole("button", { name: HEDGE_BUTTON }));
      const form = within(screen.getByRole("form", { name: /^Log Kansas City Chiefs moneyline/ }));
      fireEvent.click(form.getByRole("button", { name: "Log it" }));
      expect((await form.findByRole("alert")).textContent).toMatch(LOST);
      const said = () => screen.queryAllByRole("alert").map((each) => each.textContent.slice(0, 50));
      const PLAY = "Dallas Cowboys moneyline at FanDuel: This may have";
      const HEDGE = "Kansas City Chiefs moneyline at DraftKings: This m";

      answers["/api/promos"] = { ...promosRead, plays: [] };
      await wait(5);
      expect(said().sort()).toEqual([PLAY, HEDGE]);

      // The play is listed no more, and a read finds the hedge in the log.
      const IN_LOG = "It is in the bet log already, as bet #6.";
      const [, hedge] = promosRead.plays;
      answers["/api/promos"] = { ...promosRead, plays: [{ ...hedge, logged: IN_LOG }] };
      await wait(5);
      expect(screen.getByText(IN_LOG)).toBeTruthy();
      expect(said()).toEqual([PLAY]);
    });

    it("keeps it when a read finds the bet of a form still open in the log", async () => {
      const answers = await lose();
      const [, hedge] = promosRead.plays;
      answers["/api/promos"] = { ...promosRead, plays: [hedge] };
      await wait(5);
      // Another answer is lost while the first bet's message is at the top.
      fireEvent.click(screen.getByRole("button", { name: HEDGE_BUTTON }));
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await waitFor(() => {
        expect(screen.getAllByRole("alert")).toHaveLength(2);
      });
      expect(screen.getAllByRole("alert")[0]?.textContent).toMatch(KEPT);

      answers["/api/promos"] = { ...promosRead, plays: [{ ...hedge, logged: "In the log, as bet #6." }] };
      await wait(5);

      expect(screen.getByText("In the log, as bet #6.")).toBeTruthy();
      expect(screen.getByRole("alert").textContent).toMatch(KEPT);
    });

    it("reads the page again when a bet is logged once its form is gone", async () => {
      const slow = held();
      const answers: Record<string, unknown> = {
        "/api/promos": promosRead,
        [LOG]: slow.answer,
        "POST /api/promos/prices": { ...promosRead, plays: [] },
      };
      const asked = serve(answers);
      await openForm();
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      expect(screen.getByRole("button", { name: "Logging…" })).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      await wait(0.1);
      expect(screen.queryByRole("button", { name: "Logging…" })).toBeNull();

      const IN_LOG = "It is in the bet log already, as bet #5.";
      answers["/api/promos"] = withPlays(({ kind }) => (kind === "play" ? { logged: IN_LOG } : {}));
      slow.give(playLogged);

      expect(await screen.findByText(IN_LOG)).toBeTruthy();
      expect(asked).toEqual(["/api/promos", LOG, "POST /api/promos/prices", "/api/promos"]);
    });

    /** The bets listed once the game of the first promotion's best play has begun. */
    const begun: PromosPage = { ...promosRead, plays: promosRead.plays.slice(1) };
    const IN_LOG = "It is in the bet log already, as bet #5.";

    /** Send the open form, whose game begins before its answer comes, and then give that. */
    async function logLate(answers: Record<string, unknown>) {
      const slow = held();
      answers[LOG] = slow.answer;
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      answers["/api/promos"] = begun;
      answers["POST /api/promos/prices"] = begun;
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      await wait(0.1);
      expect(screen.queryByRole("button", { name: "Logging…" })).toBeNull();
      return slow;
    }

    it("says what was logged when its answer comes once the form is gone", async () => {
      const answers: Record<string, unknown> = { "/api/promos": promosRead };
      const asked = serve(answers);
      await openForm();
      const slow = await logLate(answers);
      expect(screen.queryByRole("status")).toBeNull();

      slow.give(playLogged);

      const said = await screen.findByRole("status");
      expect(said.textContent).toContain("Logged bet #5: Dallas Cowboys moneyline +145");
      // The service's other lines are there as well.
      for (const line of playLogged.lines) expect(said.textContent).toContain(line.text);
      await wait(0.1);
      expect(asked.filter((each) => each === "/api/promos")).toHaveLength(2);
      // The page read again does not list the bet, so this is all that says it.
      expect(screen.getByRole("status")).toBeTruthy();

      answers["POST /api/promos/prices"] = withPlays(({ kind }) => (kind === "play" ? { logged: IN_LOG } : {}));
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      expect(await screen.findByText(IN_LOG)).toBeTruthy();
      expect(screen.queryByRole("status")).toBeNull();
      // Said once, it does not come back when the bet is listed no more.
      answers["POST /api/promos/prices"] = begun;
      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      await waitFor(() => {
        expect(screen.queryByText(IN_LOG)).toBeNull();
      });
      expect(screen.queryByRole("status")).toBeNull();
    });

    it("hands over what was logged when its answer comes as the form is taken off", () => {
      const answer = new Promise<BetChanged>(() => undefined);
      let give: (said: BetChanged) => unknown = () => undefined;
      vi.spyOn(answer, "then").mockImplementation((logged) => {
        give = (said) => logged?.(said);
        return new Promise<never>(() => undefined);
      });
      const onLost = vi.fn();
      // The answer comes in the moment after the form is taken off, before React ends the
      // form's plain effects.
      function Page({ listed }: { listed: boolean }) {
        useLayoutEffect(() => {
          if (!listed) give(playLogged);
        }, [listed]);
        if (!listed) return null;
        const report = { odds: "+145", stake: "20.00", says: [] };
        return (
          <LogForm id="form" opens="Log this bet" bet="A bet" report={report} onLost={onLost} send={() => answer} />
        );
      }
      const { rerender } = render(<Page listed />);
      fireEvent.click(screen.getByRole("button", { name: /^Log this bet/ }));
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));

      rerender(<Page listed={false} />);

      expect(onLost).toHaveBeenCalledExactlyOnceWith(playLogged, true);
    });

    it("says it in place of the message when an earlier answer was lost", async () => {
      const answers = await lose();
      const slow = await logLate(answers);
      expect(screen.getByRole("alert").textContent).toMatch(KEPT);
      expect(screen.queryByRole("status")).toBeNull();

      slow.give(playLogged);

      expect((await screen.findByRole("status")).textContent).toContain("Logged bet #5");
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("says it until the page is left", async () => {
      const answers: Record<string, unknown> = { "/api/promos": promosRead };
      serve(answers);
      await openForm();
      const slow = await logLate(answers);
      slow.give(playLogged);
      await screen.findByRole("status");

      follow(links.settings);
      follow(links.promos);

      expect(await screen.findByRole("button", { name: HEDGE_BUTTON })).toBeTruthy();
      expect(screen.queryByRole("status")).toBeNull();
    });

    it("keeps nothing of a bet the service refused to log, which is not in doubt", async () => {
      const answers: Record<string, unknown> = {
        "/api/promos": promosRead,
        [LOG]: new Refusal(409, "This is no longer a bet the page recommends, so it was not logged."),
        "POST /api/promos/prices": { ...promosRead, plays: [] },
      };
      serve(answers);
      await openForm();
      fireEvent.click(screen.getByRole("button", { name: "Log it" }));
      await screen.findByRole("alert");

      fireEvent.click(screen.getByRole("button", { name: "Read prices again" }));
      await waitFor(() => {
        expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
      });

      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  it("sends an empty box as nothing, for the service to say what the bet needs", async () => {
    serve({
      "/api/promos": promosRead,
      [LOG]: new Refusal(422, "The bet cannot be saved:\n  The bet needs its odds."),
    });
    await openForm();
    fireEvent.change(screen.getByLabelText("Odds"), { target: { value: " " } });
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "ten" } });

    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/The bet needs its odds\.$/);
    expect(JSON.parse(bodiesSent()[1] as string)).toMatchObject({ odds: null, stake: "ten" });
  });

  it("closes without logging, and starts from the report's figures again", async () => {
    const asked = serve({ "/api/promos": promosRead });
    await openForm();
    fireEvent.change(screen.getByLabelText("Stake"), { target: { value: "5" } });

    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("button", { name: PLAY_BUTTON }));

    expect(screen.getByLabelText("Stake")).toHaveProperty("value", "25.00");
    expect(asked).toEqual(["/api/promos"]);
  });

  it("says a bet is in the log already in place of its button", async () => {
    const page = withPlays((play) =>
      play.kind === "play" ? { logged: "This bet is in your log, as bet #5." } : {},
    );
    serve({ "/api/promos": page });

    open(links.promos);

    expect(await screen.findByText("This bet is in your log, as bet #5.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: PLAY_BUTTON })).toBeNull();
    expect(screen.getByRole("button", { name: HEDGE_BUTTON })).toBeTruthy();
  });

  it("puts the first bet of a hedge on another bet beside the hedge", async () => {
    const other: Play = {
      ...promosRead.plays[0],
      line: 2,
      kind: "first",
      bet: "Dallas Cowboys +3.5 at FanDuel",
      version: "00112233445566aa",
    } as Play;
    const [play, hedge] = promosRead.plays as [Play, Play];
    serve({ "/api/promos": { ...promosRead, plays: [play, other, hedge] } });

    open(links.promos);

    const first = await screen.findByRole("button", {
      name: "Log the first bet: Dallas Cowboys +3.5 at FanDuel",
    });
    const line = first.closest("li") as HTMLElement;
    expect(within(line).getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Log the first bet",
      "Log the hedge",
    ]);
  });

  it("says why a play has no form, under the play", async () => {
    const why = "There is no one bet to log here.";
    serve({
      "/api/promos": { ...promosRead, plays: [], not_logged: [{ section: 0, line: 1, text: why }] },
    });

    open(links.promos);

    const said = await screen.findByText(why);
    expect(said.closest("li")?.textContent).toMatch(/^Best play:/);
    expect(screen.queryByRole("button", { name: /^Log/ })).toBeNull();
  });
});
