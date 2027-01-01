import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  bestBallLastTeamPage,
  bestBallSurvivalPage,
  cuttingTrade,
  cuttingWaiversPage,
  lineupPage,
  matchupPage,
  noMovePage,
  noBacktestPage,
  notice,
  overview,
  playoffsPage,
  dynastyTrade,
  picksTrade,
  tradePage,
  tradeTeams,
  racePage,
  settings,
  dynastyValues,
  endedTrade,
  endedValues,
  kept,
  lastTeamPage,
  stashesPage,
  survivalPage,
  valuesPage,
  waiversPage,
} from "./fixtures";
import { links } from "./router";
import { AWAY, follow, held, open, Refusal, serve } from "./testing";

const LEAGUE = "800000000000000001";

describe("the dashboard", () => {
  it("lists every league with a line on its lineup", async () => {
    serve({ "/api/overview": overview });

    open("");

    expect(screen.getByRole("status").textContent).toContain("Loading");
    const league = await screen.findByRole("link", { name: /Synthetic League/ });
    expect(league.getAttribute("href")).toBe(`#/leagues/${LEAGUE}`);
    expect(league.textContent).toContain("Synthetic Squad · 8-5-1");
    expect(league.textContent).toContain("Projected points: 61.0 now, 66.6 with these changes (+5.6).");
    expect(league.textContent).toContain("1 alert");
    expect(league.textContent).toContain("1 change to make");
    expect(league.textContent).toContain("2 coin flips");
    expect(screen.getByText("Test Manager · week 15 of 2026")).toBeTruthy();
    const other = screen.getByRole("link", { name: /Commissioner Only/ });
    expect(other.textContent).toContain("You have no team in this league.");
    expect(other.textContent).not.toContain("Lineup set");
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when a lineup needs nothing, and why a team has no calls", async () => {
    const [team] = overview.teams;
    if (team === undefined) throw new Error("the fixture has a team");
    const skipped = (leagueId: string, name: string, why: string) => ({
      ...team,
      league: { ...team.league, league_id: leagueId, name, record: null },
      summary: null,
      skipped: why,
      recommended_points: null,
      changes: 0,
      coin_flips: 0,
      alerts: 0,
    });
    const over = "This league's season is over: its playoffs ended in week 17.";
    serve({
      "/api/overview": {
        ...overview,
        teams: [
          {
            ...team,
            summary: "Projected points: 66.6. No changes to make.",
            changes: 0,
            coin_flips: 0,
            alerts: 0,
          },
          skipped("8003", "Empty League", "This team has no players."),
          skipped("8004", "Out League", "Sleeper lists no game for this team this week."),
          skipped("8005", "Done League", over),
        ],
      },
    });

    open("#/");

    const league = await screen.findByRole("link", { name: /Synthetic League/ });
    expect(league.textContent).toContain("Lineup set");
    expect(league.textContent).not.toContain("coin flip");
    expect(league.textContent).not.toContain("alert");
    const empty = screen.getByRole("link", { name: /Empty League/ });
    expect(empty.textContent).toContain("This team has no players.");
    expect(empty.textContent).toContain("Synthetic Squad");
    // Only the engine's reason, with nothing about the lineup under it.
    const out = screen.getByRole("link", { name: /Out League/ });
    expect(out.textContent).toContain("Sleeper lists no game for this team this week.");
    expect(out.textContent).not.toContain("Lineup set");
    expect(out.querySelector(".tags")).toBeNull();
    const done = screen.getByRole("link", { name: /Done League/ });
    expect(done.textContent).toContain(over);
    expect(done.querySelector(".tags")).toBeNull();
  });

  it("ends with what the figures rest on when the service says it", async () => {
    const note = "nflverse has no statistics of the 2027 season yet.";
    serve({ "/api/overview": { ...overview, notes: [note] } });

    open("");

    expect((await screen.findByText(note)).closest("main footer")).toBeTruthy();
  });

  it("ends with the leagues when there is nothing to say of the figures", async () => {
    serve({ "/api/overview": overview });

    open("");

    await screen.findByRole("link", { name: /Synthetic League/ });
    expect(document.querySelector("main footer")).toBeNull();
  });

  it("says when there are no leagues", async () => {
    serve({ "/api/overview": { ...overview, teams: [] } });

    open("");

    expect(await screen.findByText("You have no NFL leagues on Sleeper this season.")).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "No Sleeper username is set." }), { status: 503 }),
    );

    open("");

    expect((await screen.findByRole("alert")).textContent).toBe("No Sleeper username is set.");
  });

  it("reads Sleeper again on a refresh, and keeps the page until the answer comes", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/overview?refresh=true": { ...overview, week: 16 },
    });
    open("");
    await screen.findByText("Test Manager · week 15 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    const button = screen.getByRole("button", { name: "Reading Sleeper…" });
    expect(button).toHaveProperty("disabled", true);
    expect(screen.getByText("Test Manager · week 15 of 2026")).toBeTruthy();
    expect(await screen.findByText("Test Manager · week 16 of 2026")).toBeTruthy();
    expect(asked).toEqual(["/api/overview", "/api/overview?refresh=true"]);
    expect(screen.getByRole("button", { name: "Refresh from Sleeper" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("shows why a refresh failed", async () => {
    serve({ "/api/overview": overview });
    open("");
    await screen.findByText("Test Manager · week 15 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
  });
});

describe("a league's lineup", () => {
  it("shows each call with its confidence, its tags and its reasons", async () => {
    const asked = serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage });

    open(links.lineup(LEAGUE));

    expect(await screen.findByRole("heading", { name: "Synthetic League" })).toBeTruthy();
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`]);
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByText(/^Start Flex Option .* at FLEX/)).toBeTruthy();
    expect(screen.getByText(/Make these in Sleeper/)).toBeTruthy();

    const lineup = screen.getByRole("heading", { name: "Recommended lineup" }).parentElement;
    if (lineup === null) throw new Error("the lineup has a section");
    const [quarterback, flex, early, kicker] = within(lineup)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
    expect(quarterback?.textContent).toContain("QBQuinn Backer QB · KC · vs DAL");
    expect(quarterback?.textContent).toContain("12.3 ± 5.7 · 83%");
    expect(quarterback?.textContent).toContain("2.7 more than Tad Ender");
    expect(quarterback?.className).toBe("card");
    expect(flex?.className).toBe("card changed");
    expect(flex?.textContent).toContain("Questionable");
    expect(flex?.textContent).toContain("New");
    expect(flex?.textContent).toContain("Coin flip");
    expect(flex?.textContent).toContain("52%");
    expect(early?.textContent).toContain("locked");
    expect(early?.textContent).not.toContain("±");
    expect(kicker?.textContent).toContain("Nobody available");
  });

  it("says how old the injury statuses are, quietly while they are current", async () => {
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage });

    open(links.lineup(LEAGUE));

    const line = await screen.findByText(/^Injury statuses are current/);
    expect(line.className).toBe("soft");
    expect(line.closest(".warning")).toBeNull();
  });

  it("warns when the injury statuses are out of date", async () => {
    const stale = {
      ...lineupPage,
      data_age: [
        "Injury statuses are out of date: Sleeper's player list was fetched Mon Dec 14, 10:00 AM UTC, 3 d 2 h ago, past the 24-hour limit.",
        "The injury statuses may be out of date, so each confidence assumes that every player shown as able to play does play.",
      ],
      stale: true,
    };
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: stale });

    open(links.lineup(LEAGUE));

    const line = await screen.findByText(/^Injury statuses are out of date/);
    const warning = line.closest(".card");
    if (warning === null) throw new Error("the warning is a card");
    expect(warning.className).toBe("card warning");
    expect(warning.textContent).toContain("past the 24-hour limit");
    expect(warning.textContent).toContain("each confidence assumes");
  });

  it("puts a starter who only changes slot under the change he makes room for", async () => {
    const { lineup } = lineupPage;
    if (lineup === null) throw new Error("the fixture has a lineup");
    const [quarterback, flex] = lineup.calls;
    if (quarterback === undefined || flex === undefined) throw new Error("the fixture has calls");
    const room = "To make room, move Quinn Backer from SUPER_FLEX to QB. He starts either way.";
    const moved = {
      ...lineup,
      changes: [{ text: "Start Flex Option (WR, GB) at SUPER_FLEX (+5.6)", room: [room] }],
      // The quarterback starts either way, so only the player coming in is marked as new.
      calls: [{ ...quarterback, reasons: ["Already in your lineup at SUPER_FLEX."] }, flex],
    };
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: { ...lineupPage, lineup: moved } });

    open(links.lineup(LEAGUE));

    const step = await screen.findByText(room);
    expect(step.className).toBe("soft");
    expect(step.parentElement?.textContent).toContain("Start Flex Option (WR, GB) at SUPER_FLEX");
    const section = screen.getByRole("heading", { name: "Recommended lineup" }).parentElement;
    if (section === null) throw new Error("the lineup has a section");
    const cards = within(section)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
    expect(cards.map((card) => card.className)).toEqual(["card", "card changed"]);
    expect(cards[0]?.textContent).toContain("Already in your lineup at SUPER_FLEX.");
    expect(cards[0]?.textContent).not.toContain("New");
  });

  it("shows the bench and why each player sits", async () => {
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage });

    open(links.lineup(LEAGUE));

    const heading = await screen.findByRole("heading", { name: "Bench" });
    const section = heading.parentElement;
    if (section === null) throw new Error("the bench has a section");
    expect(section.textContent).toContain("48% to outscore Flex Option, a coin flip.");
    expect(section.textContent).toContain("Idle Runner RB · SEA · bye");
    expect(section.textContent).toContain("On a bye.");
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when the user has no team, and when the team has no players", async () => {
    const league = { ...lineupPage.league, team_name: null, record: null };
    serve({
      "/api/leagues/a/lineup": {
        ...lineupPage,
        league,
        lineup: null,
        skipped: "You have no team in this league.",
      },
      "/api/leagues/b/lineup": {
        ...lineupPage,
        lineup: null,
        skipped: "This team has no players.",
      },
    });

    open(links.lineup("a"));
    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.queryByText("This team has no players.")).toBeNull();

    follow(links.lineup("b"));
    expect(await screen.findByText("This team has no players.")).toBeTruthy();
    expect(screen.queryByText("You have no team in this league.")).toBeNull();
  });

  it("shows only why when the team's lineup decides nothing this week", async () => {
    const why =
      "Sleeper lists no game for this team this week, which is in the league's playoffs, " +
      "so its lineup decides nothing.";
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: { ...lineupPage, lineup: null, skipped: why } });

    open(links.lineup(LEAGUE));

    expect(await screen.findByText(why)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Recommended lineup" })).toBeNull();
    expect(screen.queryByText("This team has no players.")).toBeNull();
  });

  it("says when the league cannot be found", async () => {
    serve({});

    open(links.lineup("123"));

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
  });
});

describe("a league's waivers", () => {
  it("ranks the targets, names each drop and credits Sleeper", async () => {
    const asked = serve({
      [`/api/leagues/${LEAGUE}/lineup`]: lineupPage,
      [`/api/leagues/${LEAGUE}/waivers`]: waiversPage,
    });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.waivers(LEAGUE));

    expect(await screen.findByRole("heading", { name: "Waiver targets for weeks 15 to 17" })).toBeTruthy();
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`, `/api/leagues/${LEAGUE}/waivers`]);
    const first = screen.getByText("Add 1").closest("li");
    expect(first?.textContent).toContain("Wire Wonder WR · DET · vs GB");
    expect(first?.textContent).toContain("+15.0 points, >99% to add points");
    expect(first?.textContent).toContain("Drop Tad Ender (TE, DET).");
    expect(first?.textContent).toContain("Suggested bid: $25 of the $63 you have left.");
    expect(first?.textContent).not.toContain("Trending");
    const second = screen.getByText("Add 2").closest("li");
    expect(second?.textContent).toContain("Trending");
    // The service says who goes to an open reserve spot in place of a drop.
    expect(second?.textContent).toContain("Move Hurt Runner (RB, SEA) [IR] to reserve first.");
    expect(second?.textContent).not.toContain("Drop ");
    // A stash shows the service's verdict, not a loss this season.
    const third = screen.getByText("Add 3").closest("li");
    expect(third?.textContent).toContain(
      "stash for later seasons, +40.0 after this season and -2.0 points in it",
    );
    expect(screen.getByText("This is a keeper or dynasty league.")).toBeTruthy();
    // What the figures are comes from the service, worded for the league.
    expect(screen.getByText(/what it adds after this season, and the stashes/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Most added on Sleeper and free in this league" })).toBeTruthy();
    expect(screen.getByText("700 adds in the last 24 hours. He has no projection.")).toBeTruthy();
    expect(screen.getByText("Trending adds: Sleeper.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when no move is worth making", async () => {
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: noMovePage });

    open(links.waivers(LEAGUE));

    expect(
      await screen.findByText("No move this week: nobody available clearly beats your bench."),
    ).toBeTruthy();
    expect(screen.queryByText("Add 1")).toBeNull();
    expect(screen.queryByRole("heading", { name: /Most added/ })).toBeNull();
  });

  it("lists the stashes between seasons, with no week to pick", async () => {
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: stashesPage });

    open(links.waivers(LEAGUE));

    expect(await screen.findByRole("heading", { name: "Stashes for later seasons" })).toBeTruthy();
    expect(screen.getByText("Synthetic Squad · 8-5-1")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText(/^The 2026 season is over, so a move counts only/)).toBeTruthy();
    const first = screen.getByText("Add 1").closest("li");
    expect(first?.textContent).toContain("stash for later seasons, +911.8");
    expect(first?.textContent).toContain("Drop Last Man (WR, DAL).");
    expect(screen.getByText("This is a dynasty league between seasons.")).toBeTruthy();
  });

  it("says when the user has no team", async () => {
    const league = { ...waiversPage.league, team_name: null, record: null };
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: { ...waiversPage, league, waivers: null } });

    open(links.waivers(LEAGUE));

    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.getByText("Trending adds: Sleeper.")).toBeTruthy();
  });
});

describe("a league's matchup", () => {
  const MATCHUP = `/api/leagues/${LEAGUE}/matchup`;

  /** The cards in the section under a heading. */
  function cardsUnder(name: string): HTMLElement[] {
    const section = screen.getByRole("heading", { name }).parentElement;
    if (section === null) throw new Error(`${name} has a section`);
    return within(section)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
  }

  it("gives the chance to win, the changes and both lineups", async () => {
    const asked = serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage, [MATCHUP]: matchupPage });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.matchup(LEAGUE));

    const headline = await screen.findByText(
      "Chance to win: 20% with your lineup as set, 35% with the start/sit changes.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`, MATCHUP]);
    expect(screen.getByRole("link", { name: "Matchup" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Projected score: 51.3 ± 15.5 as set/)).toBeTruthy();
    expect(screen.getByText(/^Games on now, counted at the points so far/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "The start/sit changes" })).toBeTruthy();
    expect(screen.getByText(/^Start Spare Back \(RB, KC\) at FLEX/)).toBeTruthy();
    expect(screen.getByText(/Make these in Sleeper/)).toBeTruthy();
    expect(screen.getByText(/^No bench player raises the chance to win/)).toBeTruthy();

    const [quarterback, flex, superflex] = cardsUnder("Your starters as set");
    expect(quarterback?.textContent).toContain("QBQuinn Backer QB · KC · vs DAL");
    expect(quarterback?.textContent).toContain("19.6 ± 8.3");
    expect(flex?.textContent).toContain("Out");
    expect(flex?.textContent).toContain("0.0 · ruled out");
    expect(flex?.textContent).not.toContain("±");
    expect(superflex?.textContent).toContain("SUPER_FLEXNobody0.0");
    const [early, late] = cardsUnder("Starters for Rival Squad");
    expect(early?.textContent).toContain("17.4 · scored");
    expect(early?.textContent).not.toContain("±");
    expect(late?.textContent).toContain("11.8 ± 3.5 · 4.2 so far, game on");
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("leaves out the changes when there are none", async () => {
    const { matchup } = matchupPage;
    if (matchup === null) throw new Error("the fixture has a matchup");
    const unchanged = {
      ...matchup,
      headline: ["Chance to win: 20% with your lineup as set."],
      recommended_chance: null,
      recommended_chance_text: "",
      changes: [],
      cautions: [],
    };
    serve({ [MATCHUP]: { ...matchupPage, matchup: unchanged } });

    open(links.matchup(LEAGUE));

    expect(await screen.findByText("Chance to win: 20% with your lineup as set.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The start/sit changes" })).toBeNull();
    expect(screen.queryByText(/Make these in Sleeper/)).toBeNull();
    expect(screen.getByRole("heading", { name: "A riskier or steadier choice" })).toBeTruthy();
  });

  it("says why there is no chance to win", async () => {
    const skipped = "Sleeper lists no opponent for this team this week.";
    serve({ [MATCHUP]: { ...matchupPage, matchup: null, skipped } });

    open(links.matchup(LEAGUE));

    expect(await screen.findByText(skipped)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Your starters as set" })).toBeNull();
  });

  it("gives the chance to survive the cut in a league that cuts a team each week", async () => {
    serve({ [MATCHUP]: survivalPage });

    open(links.matchup(LEAGUE));

    const headline = await screen.findByText(/^Chance to survive this week's cut: 7%/);
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText("4 teams are left, and the lowest score this week is cut.")).toBeTruthy();
    expect(screen.getByText(/^Sleeper lists Rival Squad as your opponent/)).toBeTruthy();
    expect(screen.getByText(/^Start Tad Ender \(TE, DET\) at FLEX/)).toBeTruthy();
    expect(screen.getByText(/^No bench player raises the chance to survive the cut/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team left/ });
    const [header, mine, ...rest] = within(table).getAllByRole("row");
    expect(header?.textContent).toBe("TeamPoints+/-Lowest");
    expect(mine?.textContent).toBe("Synthetic Squad (you)55.60.893%");
    expect(rest).toHaveLength(3);
    const [quarterback, flex] = cardsUnder("Your starters as set");
    expect(quarterback?.textContent).toContain("18.2 ± 0.3");
    expect(flex?.textContent).toContain("FLEXNobody0.0");
    expect(screen.queryByText(/^Starters for/)).toBeNull();
    expect(screen.queryByText(/^Chance to win/)).toBeNull();
  });

  it("gives a best-ball league's chance to survive the cut for each team's best lineup", async () => {
    serve({ [MATCHUP]: bestBallSurvivalPage });

    open(links.matchup(LEAGUE));

    const headline = await screen.findByText(/^Chance to survive this week's cut: >99%, with each/);
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText("Projected score: 65.7 ± 0.9.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The start/sit changes" })).toBeNull();
    expect(screen.getByText(/^Sleeper sets the lineup itself in a best-ball league/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /with the projected score of its best lineup/ });
    const [header, first, ...rest] = within(table).getAllByRole("row");
    expect(header?.textContent).toBe("TeamPoints+/-Lowest");
    expect(first?.textContent).toBe("Third Team57.50.967%");
    expect(rest).toHaveLength(3);
    const [quarterback, tightEnd] = cardsUnder("Your players who can score");
    expect(quarterback?.textContent).toContain("18.2 ± 0.3");
    expect(tightEnd?.textContent).toContain("Tad Ender");
    expect(screen.queryByRole("heading", { name: "Your starters as set" })).toBeNull();
    expect(screen.getByText(/^In a best-ball league Sleeper starts each team's/)).toBeTruthy();
  });

  it("says once that the user has no team", async () => {
    const league = { ...matchupPage.league, team_name: null, record: null };
    const skipped = "You have no team in this league.";
    serve({ [MATCHUP]: { ...matchupPage, league, matchup: null, skipped } });

    open(links.matchup(LEAGUE));

    expect(await screen.findAllByText(skipped)).toHaveLength(1);
  });

  it("keeps the week chosen across the league's tabs", async () => {
    const asked = serve({ [`${MATCHUP}?week=14`]: { ...matchupPage, week: 14 } });

    open(links.matchup(LEAGUE, 14));

    await screen.findByRole("heading", { name: "Synthetic League" });
    expect(asked).toEqual([`${MATCHUP}?week=14`]);
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      links.lineup(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("href")).toBe(
      links.waivers(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Playoffs" }).getAttribute("href")).toBe(
      links.playoffs(LEAGUE, 14),
    );
  });
});

describe("a league's playoffs", () => {
  const PLAYOFFS = `/api/leagues/${LEAGUE}/playoffs`;

  it("gives the chance to win the title and each contender's chances", async () => {
    const lineup = `/api/leagues/${LEAGUE}/lineup`;
    const asked = serve({ [lineup]: lineupPage, [PLAYOFFS]: playoffsPage });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.playoffs(LEAGUE));

    const headline = await screen.findByText(
      "Chance to win the title: 18%. Chance to reach the final: 41%.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(asked).toEqual([lineup, PLAYOFFS]);
    const tab = screen.getByRole("link", { name: "Playoffs" });
    expect(tab.getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Next: round 2, in week 16, against Rival Squad \(56%\)/)).toBeTruthy();
    expect(screen.getByText(/^A round over two weeks goes to the team/)).toBeTruthy();
    expect(screen.getByText(/^Each team that can still win it/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team that can still win it/ });
    expect(within(table).getAllByRole("row").map((row) => row.textContent)).toEqual([
      "TeamFinalTitle",
      "Top Seed62%34%",
      "Fourth Team38%19%",
      "Synthetic Squad (you)41%18%",
      "Rival Squad33%16%",
      "Third Team26%13%",
    ]);
    // The chance is always from this week, so there is no week to pick.
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("draws every team's bracket, with each match's result and points so far", async () => {
    serve({ [PLAYOFFS]: playoffsPage });

    open(links.playoffs(LEAGUE));

    const bracket = await screen.findByRole("region", {
      name: "Each match on the way to the title:",
    });
    expect(within(bracket).getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      playoffsPage.playoffs?.bracket,
    );
  });

  it("still draws the bracket once the user's team is out of it", async () => {
    if (playoffsPage.playoffs === null) throw new Error("the fixture has playoffs");
    const out = "Your team is not in the playoff bracket.";
    const final =
      "The final, in week 17: Top Seed against Fourth Team. Chance to win it: Top Seed 62%, " +
      "Fourth Team 38%.";
    const playoffs = { ...playoffsPage.playoffs, headline: [out], bracket: [final] };
    serve({ [PLAYOFFS]: { ...playoffsPage, playoffs } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText(out)).toBeTruthy();
    expect(screen.getByText(final)).toBeTruthy();
  });

  it("leaves out the table once the title is won", async () => {
    if (playoffsPage.playoffs === null) throw new Error("the fixture has playoffs");
    const { table } = playoffsPage.playoffs;
    const playoffs = {
      ...playoffsPage.playoffs,
      headline: ["Rival Squad won the title."],
      table: { ...table, rows: [] },
      cautions: [],
    };
    serve({ [PLAYOFFS]: { ...playoffsPage, playoffs } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText("Rival Squad won the title.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(/^Each team that can still win it/)).toBeNull();
  });

  it("gives the chance to make the playoffs before they start", async () => {
    serve({ [PLAYOFFS]: racePage });

    open(links.playoffs(LEAGUE));

    const headline = await screen.findByText(
      "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText("3 of 8 teams make it, after the games of week 14.")).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team's record and points/ });
    const rows = within(table).getAllByRole("row");
    expect(rows.map((row) => row.textContent).slice(0, 2)).toEqual([
      "TeamRecordPointsPlayoffsBye",
      "Top Seed10-31548.90100%90%",
    ]);
    expect(rows).toHaveLength(9);
    // The race comes before the title, which takes in every bracket the race may seed.
    const title = screen.getByText("Chance to win the title: 9%. Chance to reach the final: 21%.");
    expect(table.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByRole("table")).toHaveLength(2);
    expect(screen.getByText(/takes in every bracket the games before then may seed/)).toBeTruthy();
  });

  it("gives the chance to be the last team left in a league that cuts a team each week", async () => {
    serve({ [PLAYOFFS]: lastTeamPage });

    open(links.playoffs(LEAGUE));

    const headline = await screen.findByText("Chance to be the last team left: 12%.");
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText(/^Chance to survive week 15's cut: 64%\. 4 teams are left/)).toBeTruthy();
    expect(screen.getByText(/^Sleeper has made week 14's cut/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team left/ });
    const rows = within(table).getAllByRole("row");
    expect(rows.map((row) => row.textContent).slice(0, 2)).toEqual([
      "TeamPointsWeek 15Last left",
      "Fourth Team1512.40>99%61%",
    ]);
    expect(rows).toHaveLength(5);
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(screen.getByText("Synthetic Squad · week 14")).toBeTruthy();
    expect(screen.queryByText(/^Chance to win the title/)).toBeNull();
  });

  it("says how a best-ball league that cuts a team each week counts its weeks", async () => {
    serve({ [PLAYOFFS]: bestBallLastTeamPage });

    open(links.playoffs(LEAGUE));

    const headline = await screen.findByText("Chance to be the last team left: 31%.");
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText(/^Sleeper starts each team's highest-scoring lineup/)).toBeTruthy();
    expect(screen.getByText(/^Later weeks count each team with the lineup/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team left/ });
    const rows = within(table).getAllByRole("row");
    expect(rows.map((row) => row.textContent).slice(1, 3)).toEqual([
      "Fourth Team1512.40>99%52%",
      "Synthetic Squad (you)1450.62>99%31%",
    ]);
  });

  it("says why there is no chance to make the playoffs", async () => {
    const raceSkipped =
      "Sleeper does not say how many teams make the playoffs, so the chance to make the " +
      "playoffs is left out.";
    serve({ [PLAYOFFS]: { ...playoffsPage, race_skipped: raceSkipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText(raceSkipped)).toBeTruthy();
    expect(screen.getByText("Chance to win the title: 18%. Chance to reach the final: 41%.")).toBeTruthy();
  });

  it("says why there is no chance to give", async () => {
    const skipped = "Sleeper has no playoff bracket for this league yet.";
    serve({ [PLAYOFFS]: { ...playoffsPage, playoffs: null, skipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText(skipped)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says once that the user has no team", async () => {
    const league = { ...playoffsPage.league, team_name: null, record: null };
    const skipped = "You have no team in this league.";
    serve({ [PLAYOFFS]: { ...playoffsPage, league, playoffs: null, skipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findAllByText(skipped)).toHaveLength(1);
  });

  it("shows this week's chance, and keeps the week chosen on another tab", async () => {
    const asked = serve({ [PLAYOFFS]: playoffsPage });

    open(links.playoffs(LEAGUE, 14));

    await screen.findByRole("heading", { name: "Synthetic League" });
    expect(asked).toEqual([PLAYOFFS]);
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      links.lineup(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Matchup" }).getAttribute("href")).toBe(
      links.matchup(LEAGUE, 14),
    );
  });
});

describe("a league that cuts the lowest score each week", () => {
  it("says the waiver targets' later weeks count at the chance your team is still in", async () => {
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: cuttingWaiversPage });

    open(links.waivers(LEAGUE));

    expect(await screen.findByText(/^This league cuts the lowest score each week/)).toBeTruthy();
    const first = screen.getByText("Add 1").closest("li");
    expect(first?.textContent).toContain(
      "(+1.5). At the 64% chance your team is still in then, it counts +1.0.",
    );
    expect(first?.textContent).toContain("+3.1 points, 82% to add points");
  });

  it("says each team's later weeks in a trade count at its own chance", async () => {
    serve({ [`/api/leagues/${LEAGUE}/trade?give=102&get=201`]: cuttingTrade });

    open(links.trade(LEAGUE, undefined, { give: ["102"], get: ["201"] }));

    expect(await screen.findByText(/^Each week after week 15 counts at each team's/)).toBeTruthy();
    const yours = screen.getByRole("heading", { name: "For you: +5.1 points, 80% to add points." });
    const card = yours.closest("section") as HTMLElement;
    expect(within(card).getByText(/it counts \+1\.0\.$/).textContent).toMatch(/^Week 17: \+2\.5\./);
    expect(screen.getByText(/At the 68% chance their team is still in then/)).toBeTruthy();
  });
});

describe("a league's trade", () => {
  const TRADE = `/api/leagues/${LEAGUE}/trade`;
  const RUSH_FOR_WIRE = `${TRADE}?give=102&get=201`;
  // Rush Carrier, yours, for Wire Wonder, the rival's.
  const picks = { give: ["102"], get: ["201"] };

  /** The box for a player of one side of the trade. */
  function box(side: string, player: string): HTMLInputElement {
    const group = screen.getByRole("group", { name: side });
    return within(group).getByRole<HTMLInputElement>("checkbox", { name: player });
  }

  it("picks the players from both rosters and puts them in the address", async () => {
    const asked = serve({ [TRADE]: tradeTeams });
    open(links.trade(LEAGUE));

    const team = await screen.findByRole<HTMLSelectElement>("combobox", { name: "Trade with" });
    const look = screen.getByRole<HTMLButtonElement>("button", { name: "Look at this trade" });
    expect(screen.getByRole("link", { name: "Trade" }).getAttribute("aria-current")).toBe("page");
    // With more than one team to trade with, one is picked first.
    expect(team.value).toBe("");
    expect(screen.queryByRole("group", { name: /^You get/ })).toBeNull();
    expect(look.disabled).toBe(true);

    fireEvent.click(box("You give", "Rush Carrier (RB, DAL)"));
    fireEvent.change(team, { target: { value: "2" } });
    expect(look.disabled).toBe(true);
    fireEvent.click(box("You get from Rival Manager", "Wire Wonder (WR, DET)"));
    expect(look.disabled).toBe(false);
    fireEvent.click(look);

    expect(window.location.hash).toBe(links.trade(LEAGUE, undefined, picks));
    await waitFor(() => {
      expect(asked).toEqual([TRADE, RUSH_FOR_WIRE]);
    });
  });

  it("shows what the trade does for both teams, in the service's words", async () => {
    serve({ [RUSH_FOR_WIRE]: tradePage });

    open(links.trade(LEAGUE, undefined, picks));

    const verdict = await screen.findByText(
      "Worth making: it clearly adds points to your lineups.",
    );
    expect(verdict.closest("strong")).toBeTruthy();
    expect(screen.getByText(/^A trade with Rival Manager, counted over weeks 15/)).toBeTruthy();
    const yours = screen.getByRole("heading", { name: "For you: +1.4 points, 67% to add points." });
    const card = yours.closest("section") as HTMLElement;
    expect(within(card).getAllByRole("listitem")).toHaveLength(2);
    // A side with nothing under it is a line of its own.
    expect(screen.getByText(/^For Rival Manager: -22.1 points/).tagName).not.toBe("H3");
    const table = screen.getByRole("table", { name: "Value above a replacement player" });
    expect(within(table).getAllByRole("row").map((row) => row.textContent)).toEqual([
      "PlayerValue",
      "GiveRush Carrier (RB, DAL)+14.9",
      "GetWire Wonder (WR, DET)+26.7",
    ]);
    expect(screen.getByText(/^In all you give \+14.9/)).toBeTruthy();
    expect(screen.getByText(/^These figures are estimates. The Backtest page/)).toBeTruthy();
    // The form keeps the trade picked, with the team its players are got from.
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Trade with" }).value).toBe("2");
    expect(box("You give", "Rush Carrier (RB, DAL)").checked).toBe(true);
    expect(box("You get from Rival Manager", "Wire Wonder (WR, DET)").checked).toBe(true);
  });

  it("says why a trade cannot be looked at, under the form to pick another", async () => {
    const refused = "No player on your team matches '201'.";
    const page = { ...tradeTeams, give: ["201"], get: ["202"], refused };
    serve({ [`${TRADE}?give=201&get=202`]: page });

    open(links.trade(LEAGUE, undefined, { give: ["201"], get: ["202"] }));

    expect((await screen.findByRole("alert")).textContent).toBe(refused);
    expect(screen.getByRole("button", { name: "Look at this trade" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("ticks a dynasty league's rookie picks beside its players, and asks for them by id", async () => {
    const wanted = `${TRADE}?give=102&give=pick-2027-2-1&get=pick-2027-1-3`;
    const asked = serve({ [TRADE]: dynastyTrade, [wanted]: picksTrade });
    open(links.trade(LEAGUE));
    const team = await screen.findByRole<HTMLSelectElement>("combobox", { name: "Trade with" });

    const boxes = within(screen.getByRole("group", { name: "You give" })).getAllByRole("checkbox");
    // The players come first, then the picks.
    expect(boxes).toHaveLength(6);
    expect(boxes.slice(4)).toEqual([box("You give", "2027 2nd"), box("You give", "2028 1st")]);
    fireEvent.click(box("You give", "2027 2nd"));
    fireEvent.click(box("You give", "Rush Carrier (RB, DAL)"));
    fireEvent.change(team, { target: { value: "2" } });
    fireEvent.click(box("You get from Rival Manager", "2027 1st from Third Team"));
    fireEvent.click(screen.getByRole("button", { name: "Look at this trade" }));

    const picks = { give: ["102", "pick-2027-2-1"], get: ["pick-2027-1-3"] };
    expect(window.location.hash).toBe(links.trade(LEAGUE, undefined, picks));
    expect(await screen.findByText("You get the 2027 1st from Third Team.")).toBeTruthy();
    expect(asked).toEqual([TRADE, wanted]);
  });

  it("shows a trade for a pick alone again from its address, with the picks ticked", async () => {
    const wanted = { give: picksTrade.give, get: picksTrade.get };
    serve({ [`${TRADE}?give=102&give=pick-2027-2-1&get=pick-2027-1-3`]: picksTrade });

    open(links.trade(LEAGUE, undefined, wanted));

    const table = await screen.findByRole("table", { name: "Value above a replacement player" });
    expect(within(table).getAllByRole("row").map((row) => row.textContent)).toEqual([
      "Player or pickValueLaterTotal",
      "GiveRush Carrier (RB, DAL)+14.9+3.6+18.5",
      "Give2027 2nd-+4.3+4.3",
      "Get2027 1st from Third Team-+49.2+49.2",
    ]);
    // The team is the one that has the pick, whose pick it was at first.
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Trade with" }).value).toBe("2");
    expect(box("You give", "2027 2nd").checked).toBe(true);
    expect(box("You give", "2028 1st").checked).toBe(false);
    expect(box("You get from Rival Manager", "2027 1st from Third Team").checked).toBe(true);
    expect(box("You get from Rival Manager", "2027 1st").checked).toBe(false);
  });

  it("says why a dynasty league's rookie picks are not listed", async () => {
    const reason = "No rookie pick is listed for 2027: the rookie draft is an auction.";
    serve({ [TRADE]: { ...tradeTeams, missing_picks: [reason] } });

    open(links.trade(LEAGUE));

    expect(await screen.findByText(reason)).toBeTruthy();
  });

  it("starts a new team with none of its players picked", async () => {
    serve({ [RUSH_FOR_WIRE]: tradePage });
    open(links.trade(LEAGUE, undefined, picks));
    const team = await screen.findByRole<HTMLSelectElement>("combobox", { name: "Trade with" });

    fireEvent.change(team, { target: { value: "3" } });

    expect(box("You get from Third Team", "Far Away (WR, BUF)").checked).toBe(false);
    const look = screen.getByRole<HTMLButtonElement>("button", { name: "Look at this trade" });
    expect(look.disabled).toBe(true);
    // What you give stays picked.
    expect(box("You give", "Rush Carrier (RB, DAL)").checked).toBe(true);
  });

  it("says over the form which seasons a trade counts, once the season is over", async () => {
    serve({ [TRADE]: endedTrade });

    open(links.trade(LEAGUE));

    expect(await screen.findByText(/a trade counts the seasons from 2027 on/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Look at this trade" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: /Week/ })).toBeNull();
  });

  it("offers no form in a league you have no team in", async () => {
    const league = { ...tradeTeams.league, team_name: null, record: null };
    serve({ [TRADE]: { ...tradeTeams, league, yours: null, teams: [] } });

    open(links.trade(LEAGUE));

    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Look at this trade" })).toBeNull();
  });

  it("keeps the trade picked when another week is picked", async () => {
    const asked = serve({
      [RUSH_FOR_WIRE]: tradePage,
      [`${TRADE}?week=16&give=102&get=201`]: { ...tradePage, week: 16 },
    });
    open(links.trade(LEAGUE, undefined, picks));
    const week = await screen.findByRole("combobox", { name: /Week/ });

    fireEvent.change(week, { target: { value: "16" } });

    await waitFor(() => {
      expect(asked).toEqual([RUSH_FOR_WIRE, `${TRADE}?week=16&give=102&get=201`]);
    });
  });
});

describe("a league's values", () => {
  const VALUES = `/api/leagues/${LEAGUE}/values`;

  /** The text of each row of a table, its header first. */
  function rows(name: string): (string | null)[] {
    const table = screen.getByRole("table", { name });
    return within(table)
      .getAllByRole("row")
      .map((row) => row.textContent);
  }

  it("lists your players and the league's most valuable, in the service's words", async () => {
    serve({ [VALUES]: valuesPage });

    open(links.values(LEAGUE));

    expect(await screen.findByText(/^Values for weeks 15 to 17 and the seasons/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Values" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Replacement level: QB 0.0/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Your players" })).toBeTruthy();
    expect(rows("Your players")).toEqual([
      "PlayerPointsValuePlaysSeasonsLaterTotal",
      "Quinn Backer (QB, KC)54.5+54.53 wk8.9+1124.3+1178.8",
      "Rush Carrier (RB, DAL)14.9+14.93 wk5.5+181.0+195.9",
      "Last Man (WR, DAL)10.3+0.03 wk--+0.0",
    ]);
    expect(screen.getByText("Not valued: 2 with no projection or no slot to start in.")).toBeTruthy();
    expect(rows("Your rookie picks")).toEqual([
      "PickLaterLowestHighest",
      "2027 1.03+37.4--",
      "2028 1st from Rival Manager+49.2+8.2+216.5",
    ]);
    expect(screen.getByText("Your 2 picks are worth +86.6 in all.")).toBeTruthy();
    expect(rows("The 3 most valuable in the league")).toEqual([
      "PlayerPointsValuePlaysSeasonsLaterTotalRoster",
      "1Quinn Backer (QB, KC)54.5+54.53 wk8.9+1124.3+1178.8yours",
      "2Wire Wonder (WR, DET)37.0+26.72 wk10.2+978.3+1005.0free agent",
      "3Spare Back (RB, GB)30.1+30.13 wk6.1+402.5+432.6on another team",
    ]);
    expect(screen.getByText(/^These figures are estimates .* the Backtest page/)).toBeTruthy();
  });

  it("lists more of the league's most valuable when asked, up to every one it values", async () => {
    serve({ [VALUES]: valuesPage });

    open(links.values(LEAGUE));

    // Twelve players have a value and three are listed, so nine are left.
    const more = await screen.findByRole("link", { name: "Show 9 more" });
    expect(more.getAttribute("href")).toBe(links.values(LEAGUE, undefined, 12));
  });

  it("offers no more once every player with a value is listed", async () => {
    serve({ [VALUES]: { ...valuesPage, values: { ...dynastyValues, valued: 3 } } });

    open(links.values(LEAGUE));

    await screen.findByRole("heading", { name: "Your players" });
    expect(screen.queryByRole("link", { name: /^Show \d+ more$/ })).toBeNull();
  });

  it("keeps how many are listed when another week is picked", async () => {
    const asked = serve({
      [`${VALUES}?top=12`]: { ...valuesPage, top: 12 },
      [`${VALUES}?week=16&top=12`]: { ...valuesPage, top: 12, week: 16 },
    });
    open(links.values(LEAGUE, undefined, 12));
    const week = await screen.findByRole("combobox", { name: /Week/ });

    fireEvent.change(week, { target: { value: "16" } });

    await waitFor(() => {
      expect(asked).toEqual([`${VALUES}?top=12`, `${VALUES}?week=16&top=12`]);
    });
  });

  it("shows the seasons to come, and no week to pick, once the season is over", async () => {
    serve({ [VALUES]: endedValues });

    open(links.values(LEAGUE));

    expect(await screen.findByText(/^Values for the seasons from 2027 on/)).toBeTruthy();
    expect(screen.getByText("Synthetic Squad · 8-5-1")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(rows("Your players")).toEqual([
      "PlayerPer gameSeasonsLater",
      "Quinn Backer (QB, KC)18.28.9+1124.3",
      "Rush Carrier (RB) [Unsigned]14.95.5+181.0",
    ]);
    // A team with no picks says so, with no table of them.
    expect(screen.getByRole("heading", { name: "Your rookie picks" })).toBeTruthy();
    expect(screen.getByText("You have no pick in the next 3 rookie drafts.")).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Your rookie picks" })).toBeNull();
  });

  it("has nothing on rookie picks outside a dynasty league", async () => {
    serve({ [VALUES]: { ...valuesPage, values: { ...dynastyValues, picks: null } } });

    open(links.values(LEAGUE));

    await screen.findByRole("heading", { name: "Your players" });
    expect(screen.queryByRole("heading", { name: "Your rookie picks" })).toBeNull();
  });

  it("says why a league whose season is over has no values", async () => {
    const skipped = "This league's season is over: its playoffs ended in week 17.";
    serve({ [VALUES]: { ...valuesPage, week: 18, values: null, skipped, notes: [] } });

    open(links.values(LEAGUE));

    expect(await screen.findByText(skipped)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows no values in a league you have no team in", async () => {
    const league = { ...valuesPage.league, team_name: null, record: null };
    serve({ [VALUES]: { ...valuesPage, league, values: null, notes: [] } });

    open(links.values(LEAGUE));

    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("the settings page", () => {
  it("shows what the service was started with, and never a key", async () => {
    serve({ "/api/settings": settings });

    open(links.settings);

    expect(await screen.findByText("test_manager")).toBeTruthy();
    expect(screen.getByText("Not set")).toBeTruthy();
    expect(screen.getByText("0.1.0")).toBeTruthy();
    expect(screen.getByText("Leagues, rosters and trending adds: Sleeper.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Settings" }).getAttribute("aria-current")).toBe("page");
  });

  it("says how to put the app on a home screen when the browser has not offered to", async () => {
    serve({ "/api/settings": settings });

    open(links.settings);

    await screen.findByText("test_manager");
    expect(screen.getByRole("heading", { name: "Install" })).toBeTruthy();
    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeTruthy();
    expect(screen.getByText(/Install app or Add to Home screen/)).toBeTruthy();
    expect(screen.getByText(/reaches the service over https, with a password set/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Install on this device" })).toBeNull();
  });

  it("says when the username is missing and the key is set", async () => {
    serve({ "/api/settings": { ...settings, sleeper_username: null, odds_api_key_set: true } });

    open(links.settings);

    expect(await screen.findByText("Set")).toBeTruthy();
    expect(screen.getByText("Not set")).toBeTruthy();
  });
});

describe("an address the app does not know", () => {
  it("offers the way back", () => {
    serve({});

    open("#/trades");

    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to your leagues" }).getAttribute("href")).toBe("#/");
  });
});

describe("the week picker", () => {
  it("offers the season's weeks and marks this one", async () => {
    serve({ "/api/overview": overview });

    open("");

    const picker = await screen.findByLabelText("Week");
    expect(picker).toHaveProperty("value", "15");
    const options = within(picker).getAllByRole("option");
    expect(options).toHaveLength(18);
    expect(options.map((option) => option.textContent).slice(13, 16)).toEqual([
      "14",
      "15 (this week)",
      "16",
    ]);
  });

  it("changes the address, asks for that week and keeps it on the way to a league", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/overview?week=14": { ...overview, week: 14 },
      [`/api/leagues/${LEAGUE}/lineup?week=14`]: { ...lineupPage, week: 14 },
      [`/api/leagues/${LEAGUE}/waivers?week=14`]: { ...waiversPage, week: 14 },
    });
    open("");

    fireEvent.change(await screen.findByLabelText("Week"), { target: { value: "14" } });

    expect(await screen.findByText("Test Manager · week 14 of 2026")).toBeTruthy();
    expect(window.location.hash).toBe("#/?week=14");
    expect(asked).toEqual(["/api/overview", "/api/overview?week=14"]);
    expect(screen.getByLabelText("Week")).toHaveProperty("value", "14");
    const league = screen.getByRole("link", { name: /Synthetic League/ });
    expect(league.getAttribute("href")).toBe(`#/leagues/${LEAGUE}?week=14`);

    follow(`#/leagues/${LEAGUE}?week=14`);

    expect(await screen.findByText("Synthetic Squad · 8-5-1 · week 14")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}/waivers?week=14`,
    );
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("href")).toBe("#/?week=14");
    expect(screen.getByRole("link", { name: "SportsTools" }).getAttribute("href")).toBe("#/");

    follow(`#/leagues/${LEAGUE}/waivers?week=14`);

    expect(await screen.findByRole("heading", { name: /Waiver targets/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}?week=14`,
    );
    expect(asked.slice(2)).toEqual([
      `/api/leagues/${LEAGUE}/lineup?week=14`,
      `/api/leagues/${LEAGUE}/waivers?week=14`,
    ]);
  });

  it("drops the week from the address when this week is chosen again", async () => {
    serve({
      [`/api/leagues/${LEAGUE}/lineup`]: lineupPage,
      [`/api/leagues/${LEAGUE}/lineup?week=14`]: { ...lineupPage, week: 14 },
    });
    open(`#/leagues/${LEAGUE}?week=14`);

    fireEvent.change(await screen.findByLabelText("Week"), { target: { value: "15" } });

    expect(await screen.findByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(window.location.hash).toBe(`#/leagues/${LEAGUE}`);
  });

  it("refreshes the week that is shown", async () => {
    const asked = serve({
      "/api/overview?week=14": { ...overview, week: 14 },
      "/api/overview?week=14&refresh=true": { ...overview, week: 14, user: "Test Manager again" },
    });
    open("#/?week=14");
    await screen.findByText("Test Manager · week 14 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    expect(await screen.findByText("Test Manager again · week 14 of 2026")).toBeTruthy();
    expect(asked).toEqual(["/api/overview?week=14", "/api/overview?week=14&refresh=true"]);
  });

  it("offers the way back to this week from a week the service cannot show", async () => {
    serve({});

    open(`#/leagues/${LEAGUE}/waivers?week=18`);

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
    expect(screen.getByRole("link", { name: "Show this week" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}/waivers`,
    );
  });

  it("links a week that is over to its review", async () => {
    serve({
      [`/api/leagues/${LEAGUE}/lineup?week=8`]: new Refusal(
        404,
        "Week 8 of 2026 is over. Each lineup is read as it is set now, so only week 15 and " +
          "later can be looked at.",
        { review: { season: 2026, week: 8, text: "Review the lineup you set in week 8" } },
      ),
    });

    open(links.lineup(LEAGUE, 8));

    const refusal = await screen.findByRole("alert");
    expect(refusal.textContent).toBe(
      "Week 8 of 2026 is over. Each lineup is read as it is set now, so only week 15 and later " +
        "can be looked at.",
    );
    expect(
      screen.getByRole("link", { name: "Review the lineup you set in week 8" }).getAttribute("href"),
    ).toBe("#/review?season=2026&week=8");
    expect(screen.getByRole("link", { name: "Show this week" })).toBeTruthy();
  });

  it("links a season that is over to the review of the whole of it", async () => {
    serve({
      "/api/overview": new Refusal(404, "The 2025 season is over.", {
        review: { season: 2025, week: null, text: "Review the lineups you set in 2025" },
      }),
    });

    open("");

    await screen.findByRole("alert");
    expect(
      screen.getByRole("link", { name: "Review the lineups you set in 2025" }).getAttribute("href"),
    ).toBe("#/review?season=2025");
    expect(screen.queryByRole("region", { name: "Between seasons" })).toBeNull();
  });

  it("links the dynasty leagues that go on to their values once a season is over", async () => {
    serve({
      "/api/overview": new Refusal(404, "The 2026 regular season is over.", {
        review: { season: 2026, week: null, text: "Review the lineups you set in 2026" },
        kept,
      }),
    });

    open("");

    await screen.findByRole("alert");
    const between = screen.getByRole("region", { name: "Between seasons" });
    expect(within(between).getByText(kept.text)).toBeTruthy();
    expect(
      within(between).getByRole("link", { name: "Everlasting League" }).getAttribute("href"),
    ).toBe(links.values(LEAGUE));
    expect(screen.getByRole("link", { name: "Review the lineups you set in 2026" })).toBeTruthy();
  });

  it("lists the dynasty leagues not renewed yet under the ones with a week 1", async () => {
    const note = "nflverse has no statistics of the 2027 season yet.";
    serve({ "/api/overview": { ...overview, kept, notes: [note] } });

    open("");

    await screen.findByText(/^Test Manager · week 15/);
    const between = screen.getByRole("region", { name: "Between seasons" });
    expect(within(between).getAllByRole("link")).toHaveLength(1);
    // The leagues come before the page's notes, not among them.
    expect(between.compareDocumentPosition(screen.getByText(note))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("offers no way back when no week was chosen", async () => {
    serve({});

    open("");

    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Show this week" })).toBeNull();
  });
});

describe("the main links", () => {
  it("lead to every page and mark the one that is open", async () => {
    serve({});

    open(links.bankroll);

    const nav = screen.getByRole("navigation", { name: "Main" });
    const found = within(nav)
      .getAllByRole("link")
      .map((link) => [link.textContent, link.getAttribute("href")]);
    expect(found).toEqual([
      ["Leagues", "#/"],
      ["Alerts", "#/alerts"],
      ["Exposure", "#/exposure"],
      ["Draft", "#/draft"],
      ["Promotions", "#/promos"],
      ["Smart bets", "#/smart-bets"],
      ["Check a price", "#/check-price"],
      ["Bets", "#/bets"],
      ["Review", "#/review"],
      ["Backtest", "#/backtest"],
      ["Settings", "#/settings"],
    ]);
    // The bets page has tabs of its own, and each of them is still the bets page.
    expect(within(nav).getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Leagues" }).getAttribute("aria-current")).toBeNull();
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeTruthy();
    });
  });
});

describe("a form whose answer was lost", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** Run the backtest, and lose its answer once `meanwhile` is done. */
  async function loseRun(meanwhile: () => Promise<unknown>) {
    const run = held();
    const asked = serve({
      "/api/backtest": noBacktestPage,
      "POST /api/backtest/run": run.answer,
      "/api/overview": overview,
      "/api/notice": notice,
    });
    open(links.backtest);
    fireEvent.click(await screen.findByRole("button", { name: "Run the backtest" }));
    await meanwhile();
    const before = asked.length;
    await act(async () => {
      run.give(AWAY);
      await vi.advanceTimersByTimeAsync(100);
    });
    // In steps, so that the app draws what each read brought.
    for (let gone = 0; gone < 70; gone++) await act(() => vi.advanceTimersByTimeAsync(1000));
    return asked.slice(before);
  }

  it("has its own page read again, and not the notice under it", async () => {
    const reads = await loseRun(() => Promise.resolve());

    expect(new Set(reads)).toEqual(new Set(["/api/backtest"]));
  });

  it("has no page read again that has no form, as one opened meanwhile", async () => {
    const reads = await loseRun(async () => {
      follow(links.dashboard());
      await screen.findByRole("link", { name: /Synthetic League/ });
    });

    expect(reads).toEqual([]);
  });
});

describe("the notice under every page", () => {
  it("is the service's, and stays from one page to the next", async () => {
    const asked = serve({ "/api/overview": overview, "/api/settings": settings });

    open("");

    const footer = await screen.findByRole("contentinfo");
    expect(within(footer).getAllByRole("paragraph").map((line) => line.textContent)).toEqual(
      notice.lines,
    );
    follow(links.settings);
    expect(await screen.findByText("test_manager")).toBeTruthy();
    expect(screen.getByRole("contentinfo").textContent).toContain("1-800-GAMBLER");
    // The harness answers the notice and leaves it out of the record.
    expect(asked).toEqual(["/api/overview", "/api/settings"]);
  });

  it("is not made up when the service does not answer", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/settings": settings,
      "/api/notice": new Refusal(500, "The notice could not be read."),
    });

    open("");
    await screen.findByRole("link", { name: /Synthetic League/ });
    follow(links.settings);
    await screen.findByText("test_manager");

    expect(asked.filter((address) => address === "/api/notice")).toHaveLength(1);
    expect(screen.queryByRole("contentinfo")).toBeNull();
    expect(screen.queryByText(/GAMBLER/)).toBeNull();
  });

  it("shows once the service is back, in an app opened while it was away", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      // What Caddy answers while the service starts again after an update.
      vi.spyOn(globalThis, "fetch").mockImplementation(() =>
        Promise.resolve(new Response("", { status: 502 })),
      );
      open("");
      expect((await screen.findByRole("alert")).textContent).toContain("wait a minute");
      expect(screen.queryByRole("contentinfo")).toBeNull();

      const asked = serve({ "/api/settings": settings, "/api/notice": notice });
      follow(links.settings);
      expect(await screen.findByText("test_manager")).toBeTruthy();
      await act(() => vi.advanceTimersByTimeAsync(5000));

      expect(screen.getByRole("contentinfo").textContent).toContain("1-800-GAMBLER");
      // Once it has the notice, the app does not ask for it again.
      await act(() => vi.advanceTimersByTimeAsync(60_000));
      expect(asked).toEqual(["/api/settings", "/api/notice"]);
    } finally {
      vi.useRealTimers();
    }
  });
});
