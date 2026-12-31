import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { digestPage, overview } from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const DIGEST = "/api/digest";
// Where a tap on the week's notification goes (src/sportstools/push/digest.py).
const TAPPED = "#/digest?week=15";

describe("the digest page", () => {
  it("shows the whole digest in the service's words, with a link to each league", async () => {
    const asked = serve({ [DIGEST]: digestPage });

    open(TAPPED);

    expect(await screen.findByRole("heading", { name: "Weekly digest" })).toBeTruthy();
    expect(await screen.findByText("Week 15: 1 change to make, 1 lineup alert")).toBeTruthy();
    expect(screen.getByText(digestPage.about).className).toBe("soft");
    expect(screen.getByText(/^WARNING: The injury statuses may be out of date/)).toBeTruthy();
    for (const league of digestPage.leagues) {
      const heading = screen.getByRole("heading", { name: league.name, level: 2 });
      expect(within(heading).getByRole("link").getAttribute("href")).toBe(
        `#/leagues/${league.league_id}`,
      );
      expect(screen.getByText(league.text)).toBeTruthy();
    }
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
    expect(asked).toEqual([DIGEST]);
  });

  it("is one link from the leagues", async () => {
    serve({ "/api/overview": overview, [DIGEST]: digestPage });
    open(links.dashboard());

    const link = await screen.findByRole("link", { name: "Weekly digest" });
    expect(link.getAttribute("href")).toBe("#/digest");
    follow("#/digest");

    expect(await screen.findByText("Week 15: 1 change to make, 1 lineup alert")).toBeTruthy();
  });

  it("is not offered with no league to say anything of", async () => {
    serve({ "/api/overview": { ...overview, teams: [] } });

    open(links.dashboard());

    await screen.findByText("You have no NFL leagues on Sleeper this season.");
    expect(screen.queryByRole("link", { name: "Weekly digest" })).toBeNull();
  });

  it("starts afresh when the next week's notification is tapped in an app left open", async () => {
    const asked = serve({ [DIGEST]: digestPage });
    open(TAPPED);
    await screen.findByText("Week 15: 1 change to make, 1 lineup alert");

    follow("#/digest?week=16");

    expect(screen.getByRole("status")).toBeTruthy();
    expect(await screen.findByText("Week 15: 1 change to make, 1 lineup alert")).toBeTruthy();
    expect(asked).toEqual([DIGEST, DIGEST]);
  });

  it("says why when there is no digest", async () => {
    const nothing =
      "You have no team whose lineup decides anything this week, so there is no digest.";
    serve({
      [DIGEST]: { ...digestPage, title: null, about: nothing, warnings: [], leagues: [] },
    });

    open(links.digest);

    const why = await screen.findByText(nothing);
    expect(why.className).toBe("");
    expect(screen.queryAllByRole("heading", { level: 2 })).toEqual([]);
  });

  it("says that the season is over, with the way to its review", async () => {
    const over = "The 2026 regular season is over, so there is no week left to look at.";
    const review = { season: 2026, week: null, text: "Review the lineups you set in 2026" };
    serve({ [DIGEST]: new Refusal(404, over, { review }) });

    open(TAPPED);

    expect(await screen.findByText(over)).toBeTruthy();
    expect(screen.getByRole("link", { name: review.text }).getAttribute("href")).toBe(
      "#/review?season=2026",
    );
  });

  it("reads Sleeper again when asked", async () => {
    const asked = serve({ [DIGEST]: digestPage, [`${DIGEST}?refresh=true`]: digestPage });
    open(links.digest);
    await screen.findByText(digestPage.about);

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    await screen.findByRole("button", { name: "Refresh from Sleeper" });
    expect(asked).toEqual([DIGEST, `${DIGEST}?refresh=true`]);
  });
});
