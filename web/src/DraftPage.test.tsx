import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { draft, draftPage, endedDraftPage, overview } from "./fixtures";
import { links } from "./router";
import { follow, held, open, Refusal, serve } from "./testing";
import type { DraftPage } from "./types";

const DRAFT = "/api/draft";
const REFRESH = `${DRAFT}?refresh=true`;
const ON_THE_CLOCK = "Your pick: 2.02 (4 overall). You are on the clock.";
const WAITING = "Your next pick: 3.01 (5 overall), 1 pick away.";

/** The page once the user has picked, with the rival on the clock. */
const moved: DraftPage = {
  ...draftPage,
  read: "Read from Sleeper at Thu Dec 17, 7:01 AM EST.",
  leagues: draftPage.leagues.map((found) => ({
    ...found,
    drafts: found.drafts.map((one) => ({ ...one, clock: [WAITING], on_the_clock: false })),
  })),
};

/** Let time go by on the page, with what it asks for meanwhile answered. */
async function pass(seconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(seconds * 1000);
  });
}

/** Put the page out of sight, or bring it back to the screen. */
function put(hidden: boolean) {
  vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}

describe("the draft page", () => {
  it("shows whose pick it is and who is left in the service's words", async () => {
    const asked = serve({ "/api/overview": overview, [DRAFT]: draftPage });
    open(links.dashboard());
    await screen.findByRole("heading", { name: "Your leagues" });

    follow(links.draft());

    expect(await screen.findByRole("heading", { name: "Synthetic League" })).toBeTruthy();
    expect(asked).toEqual(["/api/overview", DRAFT]);
    expect(screen.getByRole("heading", { name: "Draft", level: 1 })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Draft" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Synthetic League" }).getAttribute("href")).toBe(
      "#/leagues/800000000000000001/values",
    );
    for (const line of [
      draftPage.following,
      draftPage.read,
      "Values for weeks 15 to 17, with 2 teams.",
      "Not ranked: 1 rookie who has yet to play, with no value.",
      "Not followed: the 2026 auction draft, whose picks go in no set order.",
      "You have no team in this league.",
      ...draftPage.notes,
    ]) {
      expect(screen.getByText(line)).toBeTruthy();
    }

    const clock = screen.getByRole("status");
    expect(clock.className).toBe("card changed");
    expect(within(clock).getByText(draft.status)).toBeTruthy();
    expect(within(clock).getByText(ON_THE_CLOCK)).toBeTruthy();
    expect(screen.getByText("2.01 Third Choice (RB, SEA), Rival Manager")).toBeTruthy();
    expect(screen.getByText("1.02 Wire Wonder (WR, DET)")).toBeTruthy();

    const table = screen.getByRole("table", { name: "Best still there" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(
      draft.best?.header,
    );
    const [, first] = within(table).getAllByRole("row");
    if (first === undefined) throw new Error("the table lists a player");
    expect(within(first).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(
      draft.best?.rows[0],
    );
  });

  it("lists more of the players still there, and keeps how many in the address", async () => {
    const asked = serve({ [`${DRAFT}?top=2`]: draftPage });

    open(links.draft(2));

    // Two are shown of the seven with a value.
    const more = await screen.findByRole("link", { name: "Show 5 more" });
    expect(more.getAttribute("href")).toBe("#/draft?top=7");
    expect(asked).toEqual([`${DRAFT}?top=2`]);
  });

  it("offers no more once every player with a value is listed, or none is", async () => {
    const [found] = draftPage.leagues;
    if (found === undefined) throw new Error("the fixture has a league");
    const page = (drafts: DraftPage["leagues"][number]["drafts"]) => ({
      ...draftPage,
      leagues: [{ ...found, drafts }],
    });
    serve({
      [DRAFT]: page([{ ...draft, valued: 2 }]),
      [`${DRAFT}?top=7`]: page([
        { ...draft, best: null, left_out: ["No valued player is left."], valued: 0, yours: [] },
      ]),
    });
    open(links.draft());
    await screen.findByRole("table", { name: "Best still there" });
    expect(screen.queryByRole("link", { name: /^Show/ })).toBeNull();

    follow(links.draft(7));

    expect(await screen.findByText("No valued player is left.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("link", { name: /^Show/ })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Your picks" })).toBeNull();
  });

  it("says why there is nothing to show", async () => {
    serve({ [DRAFT]: new Refusal(503, "No Sleeper username is set.") });

    open(links.draft());

    expect((await screen.findByRole("alert")).textContent).toBe("No Sleeper username is set.");
  });
});

describe("following a draft", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("reads it again as often as the service says, until it is over", async () => {
    const answers: Record<string, unknown> = { [DRAFT]: draftPage };
    const asked = serve(answers);
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);

    answers[DRAFT] = moved;
    await pass(29);
    expect(asked).toHaveLength(1);
    await pass(2);
    expect(await screen.findByText(WAITING)).toBeTruthy();
    expect(screen.getByRole("status").className).toBe("card");
    expect(screen.getByText(moved.read)).toBeTruthy();
    expect(asked).toEqual([DRAFT, DRAFT]);

    answers[DRAFT] = endedDraftPage;
    await pass(31);
    expect(await screen.findByText("Every draft followed is over.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(asked).toHaveLength(3);

    await pass(120);
    expect(asked).toHaveLength(3);
  });

  it("keeps the draft on screen when a read fails, says why and tries again", async () => {
    const answers: Record<string, unknown> = { [DRAFT]: draftPage };
    const asked = serve(answers);
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);

    answers[DRAFT] = new Refusal(502, "Sleeper could not be reached.");
    await pass(31);
    expect((await screen.findByRole("alert")).textContent).toBe("Sleeper could not be reached.");
    expect(screen.getByText(ON_THE_CLOCK)).toBeTruthy();
    expect(screen.getByText(draftPage.read)).toBeTruthy();

    answers[DRAFT] = moved;
    await pass(31);
    expect(await screen.findByText(WAITING)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(asked).toHaveLength(3);
  });

  it("goes on after a refresh that failed", async () => {
    const answers: Record<string, unknown> = {
      [DRAFT]: draftPage,
      [REFRESH]: new Refusal(502, "Sleeper could not be reached."),
    };
    const asked = serve(answers);
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Sleeper could not be reached.");
    expect(screen.getByText(ON_THE_CLOCK)).toBeTruthy();

    answers[REFRESH] = moved;
    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));
    expect(await screen.findByText(WAITING)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();

    await pass(31);
    expect(asked).toEqual([DRAFT, REFRESH, REFRESH, DRAFT]);
  });

  it("reads once more after a refresh during which the draft was read by itself", async () => {
    const answers: Record<string, unknown> = { [DRAFT]: draftPage };
    const asked = serve(answers);
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);
    const slow = held();
    answers[REFRESH] = slow.answer;
    await pass(27);
    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));
    await pass(5);
    expect(asked).toEqual([DRAFT, REFRESH, DRAFT]);

    slow.give(moved);
    await pass(1);

    expect(asked).toEqual([DRAFT, REFRESH, DRAFT, DRAFT]);
  });

  it("reads nothing out of sight, and at once on coming back", async () => {
    const asked = serve({ [DRAFT]: draftPage });
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);

    put(true);
    await pass(300);
    expect(asked).toHaveLength(1);

    put(false);
    await waitFor(() => {
      expect(asked).toHaveLength(2);
    });
    await pass(31);
    expect(asked).toHaveLength(3);
  });

  it("stops when the page is left", async () => {
    const asked = serve({ [DRAFT]: draftPage, "/api/overview": overview });
    open(links.draft());
    await screen.findByText(ON_THE_CLOCK);

    follow(links.dashboard());
    await screen.findByRole("heading", { name: "Your leagues" });
    await pass(90);

    expect(asked).toEqual([DRAFT, "/api/overview"]);
  });
});
