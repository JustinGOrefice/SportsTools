import { describe, expect, it } from "vitest";

import { links, parse } from "./router";

describe("parse", () => {
  it.each(["", "#", "#/"])("reads %j as the dashboard", (hash) => {
    expect(parse(hash)).toEqual({ page: "dashboard" });
  });

  it("reads a league's lineup, its matchup, its waivers and its playoffs", () => {
    expect(parse("#/leagues/8001")).toEqual({ page: "league", leagueId: "8001", tab: "lineup" });
    expect(parse("#/leagues/8001/matchup")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "matchup",
    });
    expect(parse("#/leagues/8001/waivers")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "waivers",
    });
    expect(parse("#/leagues/8001/playoffs")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "playoffs",
    });
  });

  it("reads a league's trade, with the players it names on each side", () => {
    expect(parse("#/leagues/8001/trade")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "trade",
      picks: { give: [], get: [] },
    });
    expect(parse("#/leagues/8001/trade?week=16&give=101&give=KC&get=201")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "trade",
      week: 16,
      picks: { give: ["101", "KC"], get: ["201"] },
    });
    // A rookie pick rides along by its own id.
    expect(parse("#/leagues/8001/trade?give=pick-2027-1-5&get=pick-2028-2-12")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "trade",
      picks: { give: ["pick-2027-1-5"], get: ["pick-2028-2-12"] },
    });
    // Anything that cannot be an id is not a player or a pick.
    expect(parse("#/leagues/8001/trade?give=a%20b&give=101&get=")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "trade",
      picks: { give: ["101"], get: [] },
    });
  });

  it("reads a league's values, with how many of its most valuable players to list", () => {
    expect(parse("#/leagues/8001/values")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "values",
    });
    expect(parse("#/leagues/8001/values?week=16&top=40")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "values",
      week: 16,
      top: 40,
    });
  });

  it.each(["0", "1001", "12345", "4.5", "-3", "many", ""])("ignores a top of %j", (top) => {
    expect(parse(`#/leagues/8001/values?top=${top}`)).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "values",
    });
  });

  it("reads the alerts page, with the week it asks for", () => {
    expect(parse("#/alerts")).toEqual({ page: "alerts" });
    expect(parse("#/alerts?week=16")).toEqual({ page: "alerts", week: 16 });
    expect(parse("#/alerts?week=0")).toEqual({ page: "alerts" });
  });

  it("reads the digest page, with the week of the notification that opened it", () => {
    expect(parse("#/digest")).toEqual({ page: "digest" });
    // The address a tap on the notification opens (src/sportstools/push/digest.py).
    expect(parse("#/digest?week=16")).toEqual({ page: "digest", week: 16 });
    expect(parse("#/digest?week=19")).toEqual({ page: "digest" });
  });

  it("reads the exposure page, with the week it asks for", () => {
    expect(parse("#/exposure")).toEqual({ page: "exposure" });
    expect(parse("#/exposure?week=16")).toEqual({ page: "exposure", week: 16 });
    expect(parse("#/exposure?week=19")).toEqual({ page: "exposure" });
  });

  it("reads the draft page, with how many of the players still there it lists", () => {
    expect(parse("#/draft")).toEqual({ page: "draft" });
    expect(parse("#/draft?top=30")).toEqual({ page: "draft", top: 30 });
    expect(parse("#/draft?top=0")).toEqual({ page: "draft" });
    expect(parse("#/draft?week=16")).toEqual({ page: "draft" });
  });

  it("reads the smart bets page, with the sport it asks for", () => {
    expect(parse("#/smart-bets")).toEqual({ page: "smart-bets" });
    expect(parse("#/smart-bets?sport=basketball_nba")).toEqual({
      page: "smart-bets",
      sport: "basketball_nba",
    });
    expect(parse("#/smart-bets/basketball_nba")).toEqual({ page: "unknown" });
  });

  it.each(["", "a b", "../events", "x".repeat(65)])("ignores a sport of %j", (sport) => {
    expect(parse(`#/smart-bets?sport=${encodeURIComponent(sport)}`)).toEqual({
      page: "smart-bets",
    });
  });

  it("reads the pages that stand alone", () => {
    expect(parse("#/settings")).toEqual({ page: "settings" });
    expect(parse("#/promos")).toEqual({ page: "promos" });
    expect(parse("#/check-price")).toEqual({ page: "check-price" });
    expect(parse("#/check-price/spreads")).toEqual({ page: "unknown" });
    expect(parse("#/backtest")).toEqual({ page: "backtest" });
  });

  it("reads the review of the lineups, with the season and the week it asks for", () => {
    expect(parse("#/review")).toEqual({ page: "review", tab: "lineups" });
    expect(parse("#/review?season=2025")).toEqual({ page: "review", tab: "lineups", season: 2025 });
    expect(parse("#/review?week=8")).toEqual({ page: "review", tab: "lineups", week: 8 });
    expect(parse("#/review?season=2025&week=8")).toEqual({
      page: "review",
      tab: "lineups",
      season: 2025,
      week: 8,
    });
  });

  it("reads the league the review of the lineups asks for", () => {
    expect(parse("#/review?season=2026&week=8&league=8001")).toEqual({
      page: "review",
      tab: "lineups",
      season: 2026,
      week: 8,
      league: "8001",
    });
    expect(parse("#/review?league=800000000000000002")).toEqual({
      page: "review",
      tab: "lineups",
      league: "800000000000000002",
    });
    // Only the lineups are reviewed a league at a time.
    expect(parse("#/review/draft?league=8001")).toEqual({ page: "review", tab: "draft" });
  });

  it.each(["", "a b", "8001/2", "x".repeat(65)])("ignores a league of %j", (league) => {
    expect(parse(`#/review?league=${encodeURIComponent(league)}`)).toEqual({
      page: "review",
      tab: "lineups",
    });
  });

  it("reads the review of the draft, the trades and the waivers, with a season but no week", () => {
    expect(parse("#/review/draft")).toEqual({ page: "review", tab: "draft" });
    expect(parse("#/review/trades?season=2025")).toEqual({
      page: "review",
      tab: "trades",
      season: 2025,
    });
    expect(parse("#/review/waivers?season=2025&week=8")).toEqual({
      page: "review",
      tab: "waivers",
      season: 2025,
    });
  });

  it.each(["25", "02025", "20x5", "", "next", "2025.0"])("ignores a season of %j", (season) => {
    expect(parse(`#/review?season=${season}`)).toEqual({ page: "review", tab: "lineups" });
    expect(parse(`#/review/draft?season=${season}`)).toEqual({ page: "review", tab: "draft" });
  });

  it("reads the bet log, the bankroll and a year's results", () => {
    expect(parse("#/bets")).toEqual({ page: "bets", tab: "log" });
    expect(parse("#/bets/bankroll")).toEqual({ page: "bets", tab: "bankroll" });
    expect(parse("#/bets/year")).toEqual({ page: "bets", tab: "year" });
    expect(parse("#/bets/year/2026")).toEqual({ page: "bets", tab: "year", year: 2026 });
  });

  it("reads the week an address asks for", () => {
    expect(parse("#/?week=14")).toEqual({ page: "dashboard", week: 14 });
    expect(parse("#?week=1")).toEqual({ page: "dashboard", week: 1 });
    expect(parse("#/leagues/8001?week=18")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "lineup",
      week: 18,
    });
    expect(parse("#/leagues/123/waivers?week=14")).toEqual({
      page: "league",
      leagueId: "123",
      tab: "waivers",
      week: 14,
    });
  });

  it.each(["0", "19", "-3", "1.5", "14x", "", "two", "014", "1e1"])(
    "ignores a week of %j",
    (week) => {
      expect(parse(`#/?week=${week}`).page).toBe("dashboard");
      expect(parse(`#/?week=${week}`)).toHaveProperty("week", undefined);
      expect(parse(`#/leagues/8001?week=${week}`)).toHaveProperty("week", undefined);
    },
  );

  it("ignores a week on a page that has none", () => {
    expect(parse("#/settings?week=14")).toEqual({ page: "settings" });
    expect(parse("#/bets?week=14")).toEqual({ page: "bets", tab: "log" });
  });

  it.each([
    "#/leagues",
    "#/leagues/8001/trades",
    "#/leagues/8001/matchup/more",
    "#/leagues/8001/playoffs/2026",
    "#/leagues/8001/values/40",
    "#/exposure/more",
    "#/alerts/more",
    "#/digest/more",
    "#/draft/more",
    "#/settings/more",
    "#/trades",
    "#/promos/more",
    "#/bets/more",
    "#/bets/bankroll/more",
    "#/bets/year/26",
    "#/bets/year/next",
    "#/bets/year/2026/more",
    "#/review/2025",
    "#/review/lineups",
    "#/review/draft/2025",
    "#/review/playoffs",
    "#/constructor",
  ])("does not know %j", (hash) => {
    expect(parse(hash)).toEqual({ page: "unknown" });
  });

  // decodeURIComponent throws on these, and a throw while drawing would blank the app.
  it.each(["#/leagues/100%", "#/leagues/%E0", "#/%", "#/leagues/8001/%zz", "#/%?week=14"])(
    "does not know %j, which is not a well-formed address",
    (hash) => {
      expect(parse(hash)).toEqual({ page: "unknown" });
    },
  );

  it("reads back the links it gives, whatever the league's id holds", () => {
    expect(parse(links.lineup("a/b c"))).toEqual({ page: "league", leagueId: "a/b c", tab: "lineup" });
    expect(parse(links.lineup("a?b", 3))).toEqual({
      page: "league",
      leagueId: "a?b",
      tab: "lineup",
      week: 3,
    });
    expect(parse(links.waivers("8001"))).toEqual({ page: "league", leagueId: "8001", tab: "waivers" });
    expect(parse(links.matchup("a/b c", 16))).toEqual({
      page: "league",
      leagueId: "a/b c",
      tab: "matchup",
      week: 16,
    });
    expect(parse(links.playoffs("8001", 14))).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "playoffs",
      week: 14,
    });
    expect(parse(links.waivers("8001", 14))).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "waivers",
      week: 14,
    });
    expect(parse(links.trade("a/b c", 16, { give: ["101", "102"], get: ["201"] }))).toEqual({
      page: "league",
      leagueId: "a/b c",
      tab: "trade",
      week: 16,
      picks: { give: ["101", "102"], get: ["201"] },
    });
    expect(parse(links.values("a/b c"))).toEqual({
      page: "league",
      leagueId: "a/b c",
      tab: "values",
    });
    expect(parse(links.values("a/b c", 16, 40))).toEqual({
      page: "league",
      leagueId: "a/b c",
      tab: "values",
      week: 16,
      top: 40,
    });
    expect(parse(links.dashboard())).toEqual({ page: "dashboard" });
    expect(parse(links.dashboard(14))).toEqual({ page: "dashboard", week: 14 });
    expect(parse(links.exposure())).toEqual({ page: "exposure" });
    expect(parse(links.exposure(16))).toEqual({ page: "exposure", week: 16 });
    expect(parse(links.alerts())).toEqual({ page: "alerts" });
    expect(parse(links.alerts(16))).toEqual({ page: "alerts", week: 16 });
    expect(parse(links.digest)).toEqual({ page: "digest" });
    expect(parse(links.draft())).toEqual({ page: "draft" });
    expect(parse(links.draft(30))).toEqual({ page: "draft", top: 30 });
    expect(parse(links.settings)).toEqual({ page: "settings" });
    expect(parse(links.promos)).toEqual({ page: "promos" });
    expect(parse(links.checkPrice)).toEqual({ page: "check-price" });
    expect(parse(links.smartBets())).toEqual({ page: "smart-bets" });
    expect(parse(links.smartBets("icehockey_nhl"))).toEqual({
      page: "smart-bets",
      sport: "icehockey_nhl",
    });
    expect(parse(links.bets)).toEqual({ page: "bets", tab: "log" });
    expect(parse(links.bankroll)).toEqual({ page: "bets", tab: "bankroll" });
    expect(parse(links.year())).toEqual({ page: "bets", tab: "year" });
    expect(parse(links.year(2025))).toEqual({ page: "bets", tab: "year", year: 2025 });
    expect(parse(links.backtest)).toEqual({ page: "backtest" });
    expect(parse(links.review())).toEqual({ page: "review", tab: "lineups" });
    expect(parse(links.review(2025, 8))).toEqual({
      page: "review",
      tab: "lineups",
      season: 2025,
      week: 8,
    });
    expect(parse(links.review(2025, 8, "8001"))).toEqual({
      page: "review",
      tab: "lineups",
      season: 2025,
      week: 8,
      league: "8001",
    });
    expect(parse(links.reviewDraft())).toEqual({ page: "review", tab: "draft" });
    expect(parse(links.reviewTrades(2025))).toEqual({ page: "review", tab: "trades", season: 2025 });
    expect(parse(links.reviewWaivers())).toEqual({ page: "review", tab: "waivers" });
  });
});

describe("links", () => {
  it("carry a week only when one is chosen", () => {
    expect(links.dashboard()).toBe("#/");
    expect(links.dashboard(14)).toBe("#/?week=14");
    expect(links.lineup("123")).toBe("#/leagues/123");
    expect(links.waivers("123", 14)).toBe("#/leagues/123/waivers?week=14");
    expect(links.matchup("123")).toBe("#/leagues/123/matchup");
    expect(links.matchup("123", 14)).toBe("#/leagues/123/matchup?week=14");
    expect(links.playoffs("123")).toBe("#/leagues/123/playoffs");
    expect(links.playoffs("123", 14)).toBe("#/leagues/123/playoffs?week=14");
    expect(links.trade("123")).toBe("#/leagues/123/trade");
    expect(links.trade("123", 14, { give: ["101"], get: ["201", "202"] })).toBe(
      "#/leagues/123/trade?week=14&give=101&get=201&get=202",
    );
    expect(links.exposure()).toBe("#/exposure");
    expect(links.exposure(14)).toBe("#/exposure?week=14");
    expect(links.alerts()).toBe("#/alerts");
    expect(links.alerts(14)).toBe("#/alerts?week=14");
    expect(links.draft()).toBe("#/draft");
    expect(links.draft(30)).toBe("#/draft?top=30");
    expect(links.review()).toBe("#/review");
    expect(links.review(2025)).toBe("#/review?season=2025");
    expect(links.review(undefined, 8)).toBe("#/review?week=8");
    expect(links.review(2025, 8)).toBe("#/review?season=2025&week=8");
    expect(links.review(2026, 8, "8001")).toBe("#/review?season=2026&week=8&league=8001");
    expect(links.review(undefined, undefined, "8001")).toBe("#/review?league=8001");
    expect(links.reviewDraft()).toBe("#/review/draft");
    expect(links.reviewTrades(2025)).toBe("#/review/trades?season=2025");
    expect(links.reviewWaivers(2025)).toBe("#/review/waivers?season=2025");
  });
});
