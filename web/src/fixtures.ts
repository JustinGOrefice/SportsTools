// Made-up answers in the service's shapes, for the tests. Nothing here is a real league,
// team or player.

import type {
  AlertsPage,
  BacktestPage,
  BankrollPage,
  BetChanged,
  BetDetails,
  BetsPage,
  CheckPricePage,
  DigestPage,
  Draft,
  DraftPage,
  ExposurePage,
  Item,
  KeptLeagues,
  LineupPage,
  MatchupPage,
  Notice,
  PlayoffsPage,
  Overview,
  Player,
  PriceCheck,
  PromosPage,
  SameGameCheck,
  ReviewPage,
  RosterReviewPage,
  Settings,
  SmartBetsPage,
  SummaryPage,
  TradePage,
  TradeTeam,
  Values,
  ValuesPage,
  WaiversPage,
} from "./types";

export function player(name: string, fields: Partial<Player> = {}): Player {
  return {
    player_id: name.toLowerCase().replace(" ", "-"),
    name,
    position: "WR",
    team: "MIA",
    injury_status: null,
    points: 12.34,
    spread: 5.67,
    game: "BUF",
    kickoff: "2026-12-20T18:00:00Z",
    bye: false,
    ...fields,
  };
}

const league = {
  league_id: "800000000000000001",
  name: "Synthetic League",
  season: "2026",
  team_name: "Synthetic Squad",
  record: "8-5-1",
};

/** The weeks the made-up season has games in, and the week it is now. */
const weeks = {
  weeks: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
  current_week: 15,
};

const noTeam = {
  league_id: "800000000000000002",
  name: "Commissioner Only",
  season: "2026",
  team_name: null,
  record: null,
};

export const overview: Overview = {
  user: "Test Manager",
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  teams: [
    {
      league,
      summary: "Projected points: 61.0 now, 66.6 with these changes (+5.6).",
      skipped: null,
      recommended_points: 66.6,
      changes: 1,
      coin_flips: 2,
      alerts: 1,
    },
    {
      league: noTeam,
      summary: null,
      skipped: "You have no team in this league.",
      recommended_points: null,
      changes: 0,
      coin_flips: 0,
      alerts: 0,
    },
  ],
  kept: null,
  notes: [],
};

const quarterback = player("Quinn Backer", { position: "QB", team: "KC", game: "DAL" });
const flex = player("Flex Option", { team: "GB", game: "@DET", injury_status: "Questionable" });
const tightEnd = player("Tad Ender", { position: "TE", team: "DET", game: "GB", points: 9.6 });

export const lineupPage: LineupPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  lineup: {
    current_points: 61.0,
    recommended_points: 66.6,
    gain: 5.6,
    summary: "Projected points: 61.0 now, 66.6 with these changes (+5.6).",
    changes: [
      {
        text: "Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+5.6)",
        room: [],
      },
    ],
    calls: [
      {
        slot: "QB",
        player: quarterback,
        was: quarterback,
        alternative: tightEnd,
        confidence: 0.83,
        confidence_text: "83%",
        coin_flip: false,
        changed: false,
        locked: false,
        reasons: ["Projected for 12.3 points, 2.7 more than Tad Ender."],
      },
      {
        slot: "FLEX",
        player: flex,
        was: null,
        alternative: tightEnd,
        confidence: 0.52,
        confidence_text: "52%",
        coin_flip: true,
        changed: true,
        locked: false,
        reasons: ["Listed as questionable. Check before kickoff."],
      },
      {
        slot: "FLEX",
        player: player("Early Starter", { points: null, spread: null }),
        was: null,
        alternative: null,
        confidence: null,
        confidence_text: "",
        coin_flip: false,
        changed: false,
        locked: true,
        reasons: [],
      },
      {
        slot: "K",
        player: null,
        was: null,
        alternative: null,
        confidence: null,
        confidence_text: "",
        coin_flip: false,
        changed: false,
        locked: false,
        reasons: ["Nobody on the bench can fill this slot."],
      },
    ],
    bench: [
      {
        player: tightEnd,
        instead_of: flex,
        chance: 0.48,
        verdict: "48% to outscore Flex Option, a coin flip",
        coin_flip: true,
        reasons: [],
      },
      {
        player: player("Idle Runner", { position: "RB", team: "SEA", game: "bye", bye: true }),
        instead_of: null,
        chance: null,
        verdict: "",
        coin_flip: false,
        reasons: ["On a bye."],
      },
    ],
  },
  skipped: null,
  notes: [
    "A call within 5 percentage points of 50% is a coin flip.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
  data_age: [
    "Injury statuses are current: Sleeper's player list was fetched Thu Dec 17, 10:00 AM UTC, 2 h 0 min ago. Sleeper asks for it at most once a day.",
  ],
  stale: false,
  statuses_as_of: "2026-12-17T10:00:00Z",
  projections_as_of: "2026-12-17T11:30:00Z",
};

/** The two other teams of the made-up league, as its Trade tab lists them. */
const rival: TradeTeam = {
  roster_id: 2,
  name: "Rival Manager",
  players: [
    { player_id: "202", text: "Spare Back (RB, GB)" },
    { player_id: "201", text: "Wire Wonder (WR, DET)" },
  ],
  picks: [],
};
const third: TradeTeam = {
  roster_id: 3,
  name: "Third Team",
  players: [{ player_id: "301", text: "Far Away (WR, BUF)" }],
  picks: [],
};

/** The made-up league's Trade tab before a trade is picked: your players and the rival's. */
export const tradeTeams: TradePage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  counted: null,
  yours: [
    { player_id: "101", text: "Quinn Backer (QB, KC)" },
    { player_id: "102", text: "Rush Carrier (RB, DAL)" },
    { player_id: "108", text: "Flex Option (WR, GB) [Questionable]" },
    { player_id: "107", text: "Hurt Runner (RB, SEA) [IR]" },
  ],
  your_picks: [],
  teams: [rival, third],
  missing_picks: [],
  give: [],
  get: [],
  trade: null,
  refused: null,
  notes: [],
};

/** The tab once Rush Carrier is picked to give and Wire Wonder to get, in the service's words. */
export const tradePage: TradePage = {
  ...tradeTeams,
  give: ["102"],
  get: ["201"],
  trade: {
    lead: [
      "A trade with Rival Manager, counted over weeks 15 to 17.",
      "You give Rush Carrier (RB, DAL).",
      "You get Wire Wonder (WR, DET).",
    ],
    verdict: "Worth making: it clearly adds points to your lineups.",
    yours: {
      heading: "For you: +1.4 points, 67% to add points.",
      lines: [
        "Week 15: +3.8. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).",
        "Week 16: -5.0. Out: Rush Carrier (RB, DAL).",
      ],
    },
    theirs: {
      heading:
        "For Rival Manager: -22.1 points, <1% to add points. By these projections it costs them.",
      lines: [],
    },
    values_title: "Value above a replacement player",
    values: {
      header: ["", "Player", "Value"],
      rows: [
        ["Give", "Rush Carrier (RB, DAL)", "+14.9"],
        ["Get", "Wire Wonder (WR, DET)", "+26.7"],
      ],
    },
    values_lines: ["In all you give +14.9 and get +26.7, a difference of +11.8."],
  },
  notes: [
    "These figures are estimates. The Backtest page checks the projections behind them " +
      "against past seasons, but not the trade percentages.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/**
 * The Trade tab of a dynasty league, where rookie picks change hands too. Your first-round pick
 * of 2027 went to the rival, who has the third team's besides its own.
 */
export const dynastyTrade: TradePage = {
  ...tradeTeams,
  your_picks: [
    { pick_id: "pick-2027-2-1", text: "2027 2nd" },
    { pick_id: "pick-2028-1-1", text: "2028 1st" },
  ],
  teams: [
    {
      ...rival,
      picks: [
        { pick_id: "pick-2027-1-2", text: "2027 1st" },
        { pick_id: "pick-2027-1-1", text: "2027 1st from Synthetic Squad" },
        { pick_id: "pick-2027-1-3", text: "2027 1st from Third Team" },
      ],
    },
    third,
  ],
};

/** That tab once Rush Carrier and a pick are picked to give, and a pick alone to get. */
export const picksTrade: TradePage = {
  ...dynastyTrade,
  give: ["102", "pick-2027-2-1"],
  get: ["pick-2027-1-3"],
  trade: {
    lead: [
      "A trade with Rival Manager, counted over weeks 15 to 17.",
      "You give Rush Carrier (RB, DAL) and the 2027 2nd.",
      "You get the 2027 1st from Third Team.",
    ],
    verdict:
      "Worth making for the seasons after this one: it adds at least 60 points this season and " +
      "after it together.",
    yours: {
      heading: "For you: -7.6 points, 12% to add points; +41.3 after this season.",
      lines: [],
    },
    theirs: {
      heading:
        "For Rival Manager: +2.0 points, 55% to add points; -41.3 after this season. By these " +
        "projections it costs them.",
      lines: [],
    },
    values_title: "Value above a replacement player",
    values: {
      header: ["", "Player or pick", "Value", "Later", "Total"],
      rows: [
        ["Give", "Rush Carrier (RB, DAL)", "+14.9", "+3.6", "+18.5"],
        ["Give", "2027 2nd", "-", "+4.3", "+4.3"],
        ["Get", "2027 1st from Third Team", "-", "+49.2", "+49.2"],
      ],
    },
    values_lines: [
      "In all you give +22.8 and get +49.2, a difference of +26.4.",
      "A round 1 pick counts the average over its round, from +8.2 to +216.5 by where it falls.",
    ],
  },
};

/** The made-up league's values as a dynasty league, its 3 most valuable players listed. */
export const dynastyValues: Values = {
  lead: [
    "Values for weeks 15 to 17 and the seasons after this one, with 2 teams.",
    "Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); TE 0.0 (the 3rd " +
      "best); WR 10.3 (the 5th best).",
  ],
  yours_title: "Your players",
  yours: {
    header: ["Player", "Points", "Value", "Plays", "Seasons", "Later", "Total"],
    rows: [
      ["Quinn Backer (QB, KC)", "54.5", "+54.5", "3 wk", "8.9", "+1124.3", "+1178.8"],
      ["Rush Carrier (RB, DAL)", "14.9", "+14.9", "3 wk", "5.5", "+181.0", "+195.9"],
      ["Last Man (WR, DAL)", "10.3", "+0.0", "3 wk", "-", "-", "+0.0"],
    ],
  },
  unvalued: "Not valued: 2 with no projection or no slot to start in.",
  picks: {
    title: "Your rookie picks",
    table: {
      header: ["Pick", "Later", "Lowest", "Highest"],
      rows: [
        ["2027 1.03", "+37.4", "-", "-"],
        ["2028 1st from Rival Manager", "+49.2", "+8.2", "+216.5"],
      ],
    },
    lines: ["Your 2 picks are worth +86.6 in all."],
  },
  best_title: "The 3 most valuable in the league",
  best: {
    header: ["", "Player", "Points", "Value", "Plays", "Seasons", "Later", "Total", "Roster"],
    rows: [
      [
        "1",
        "Quinn Backer (QB, KC)",
        "54.5",
        "+54.5",
        "3 wk",
        "8.9",
        "+1124.3",
        "+1178.8",
        "yours",
      ],
      [
        "2",
        "Wire Wonder (WR, DET)",
        "37.0",
        "+26.7",
        "2 wk",
        "10.2",
        "+978.3",
        "+1005.0",
        "free agent",
      ],
      [
        "3",
        "Spare Back (RB, GB)",
        "30.1",
        "+30.1",
        "3 wk",
        "6.1",
        "+402.5",
        "+432.6",
        "on another team",
      ],
    ],
  },
  valued: 12,
};

/** The made-up league's Values tab, with those values. */
export const valuesPage: ValuesPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  top: 3,
  values: dynastyValues,
  skipped: null,
  notes: [
    "These figures are estimates from the projections, which the Backtest page checks against " +
      "past seasons.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The league's Values tab once its season is over, when only the seasons to come count. */
export const endedValues: ValuesPage = {
  ...valuesPage,
  week: null,
  weeks: [],
  current_week: null,
  top: 20,
  values: {
    lead: [
      "Values for the seasons from 2027 on, with 2 teams. This league's 2026 season is over, so " +
        "nothing of it counts.",
      "Replacement level, in points a game: QB 0.0 (the 3rd best); WR 10.3 (the 5th best).",
    ],
    yours_title: "Your players",
    yours: {
      header: ["Player", "Per game", "Seasons", "Later"],
      rows: [
        ["Quinn Backer (QB, KC)", "18.2", "8.9", "+1124.3"],
        ["Rush Carrier (RB) [Unsigned]", "14.9", "5.5", "+181.0"],
      ],
    },
    unvalued: null,
    picks: {
      title: "Your rookie picks",
      table: null,
      lines: ["You have no pick in the next 3 rookie drafts."],
    },
    best_title: "The 1 most valuable in the league",
    best: {
      header: ["", "Player", "Per game", "Seasons", "Later", "Roster"],
      rows: [["1", "Quinn Backer (QB, KC)", "18.2", "8.9", "+1124.3", "yours"]],
    },
    valued: 1,
  },
  notes: ["A player who has yet to play in the NFL has no value here."],
};

/** The Trade tab then, before a trade is picked. */
export const endedTrade: TradePage = {
  ...tradeTeams,
  week: null,
  weeks: [],
  current_week: null,
  counted: "This league's 2026 season is over, so a trade counts the seasons from 2027 on.",
};

/** The dynasty leagues with no week to look at between seasons, as the service lists them. */
export const kept: KeptLeagues = {
  text:
    "With no week of 2026 left, a dynasty league's values and trades count the seasons from " +
    "2027 on:",
  leagues: [{ league_id: league.league_id, name: "Everlasting League" }],
};

export const waiversPage: WaiversPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  waivers: {
    heading: "Waiver targets for weeks 15 to 17",
    intro:
      "The points each move adds to your best lineup this season and the probability that it " +
      "adds any, what it adds after this season, and the stashes for later seasons.",
    targets: [
      {
        player: player("Wire Wonder", { team: "DET", game: "GB" }),
        drop: tightEnd,
        gain: 15.04,
        chance: 0.999,
        chance_text: ">99%",
        later: 0,
        stash: false,
        verdict: "+15.0 points, >99% to add points",
        trending: false,
        reasons: ["Suggested bid: $25 of the $63 you have left."],
      },
      {
        player: player("Spare Back", { position: "RB", team: "GB", game: "@DET" }),
        drop: null,
        gain: 7.08,
        chance: 0.91,
        chance_text: "91%",
        later: 0,
        stash: false,
        verdict: "+7.1 points, 91% to add points",
        trending: true,
        reasons: [
          "Move Hurt Runner (RB, SEA) [IR] to reserve first.",
          "Trending on Sleeper: added 2,600 times in the last 24 hours.",
        ],
      },
      {
        player: player("Young Stash", { position: "WR", team: "MIA", game: "NYJ" }),
        drop: null,
        gain: -2.0,
        chance: 0.45,
        chance_text: "45%",
        later: 40.0,
        stash: true,
        verdict: "stash for later seasons, +40.0 after this season and -2.0 points in it",
        trending: false,
        reasons: [],
      },
    ],
    no_move: null,
    keeper_note: "This is a keeper or dynasty league.",
    watched: [
      {
        player: player("New Signing", { position: "RB", team: "KC", points: null, spread: null }),
        note: "700 adds in the last 24 hours. He has no projection.",
      },
    ],
  },
  notes: ["Trending adds: Sleeper."],
};

export const noMovePage: WaiversPage = {
  ...waiversPage,
  waivers: {
    heading: "Waiver targets for week 17",
    intro: "The points each move adds to your best lineup, and the probability that it adds any.",
    targets: [],
    no_move: "No move this week: nobody available clearly beats your bench.",
    keeper_note: null,
    watched: [],
  },
};

/** The Waivers tab between seasons, in a dynasty league renewed for the next one. */
export const stashesPage: WaiversPage = {
  ...waiversPage,
  season: 2027,
  week: null,
  weeks: [],
  current_week: null,
  waivers: {
    heading: "Stashes for later seasons",
    intro:
      "The 2026 season is over, so a move counts only the seasons from 2027 on. What each move " +
      "adds in those seasons, with the moves above it made.",
    targets: [
      {
        player: player("Sore Catcher", { team: "BUF", points: null, spread: null, game: "", kickoff: null }),
        drop: player("Last Man", { team: "DAL", points: null, spread: null, game: "", kickoff: null }),
        gain: 0,
        chance: 0,
        chance_text: "0%",
        later: 911.8,
        stash: true,
        verdict: "stash for later seasons, +911.8",
        trending: false,
        reasons: [
          "Over the seasons from 2027 on: Sore Catcher is worth 911.8 points over a replacement " +
            "player, and Last Man 0.0 (+911.8).",
        ],
      },
    ],
    no_move: null,
    keeper_note: "This is a dynasty league between seasons.",
    watched: [],
  },
  notes: ["These figures are estimates from the projections."],
};

export const matchupPage: MatchupPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-19T15:00:00Z",
  matchup: {
    opponent: "Rival Squad",
    headline: [
      "Chance to win: 20% with your lineup as set, 35% with the start/sit changes.",
      "Projected score: 51.3 ± 15.5 as set and 60.7 ± 17.0 with the changes, against 69.6 ± 15.5.",
    ],
    chance: 0.202,
    chance_text: "20%",
    recommended_chance: 0.349,
    recommended_chance_text: "35%",
    changes: [
      {
        text: "Start Spare Back (RB, KC) at FLEX in place of Hurt Runner (RB, SEA) [Out] (+9.4)",
        room: [],
      },
    ],
    risk: [
      "No bench player raises the chance to win by 0.5 percentage points or more, so the " +
        "lineup with the most expected points also gives the best chance.",
    ],
    mine: {
      team_name: "Synthetic Squad",
      title: "Your starters as set",
      points: 51.3,
      spread: 15.5,
      starters: [
        {
          slot: "QB",
          player: player("Quinn Backer", {
            position: "QB",
            team: "KC",
            game: "DAL",
            points: 19.6,
            spread: 8.3,
          }),
          points: 19.6,
          spread: 8.3,
          label: "",
        },
        {
          slot: "FLEX",
          player: player("Hurt Runner", {
            position: "RB",
            team: "SEA",
            game: "NYJ",
            injury_status: "Out",
          }),
          points: 0,
          spread: null,
          label: "ruled out",
        },
        { slot: "SUPER_FLEX", player: null, points: 0, spread: null, label: "" },
      ],
    },
    theirs: {
      team_name: "Rival Squad",
      title: "Starters for Rival Squad",
      points: 69.6,
      spread: 15.5,
      starters: [
        {
          slot: "FLEX",
          player: player("Early Bird", { team: "NE", game: "MIN" }),
          points: 17.4,
          spread: null,
          label: "scored",
        },
        {
          slot: "WR",
          player: player("Late Show", { team: "MIA", game: "@BUF" }),
          points: 11.8,
          spread: 3.5,
          label: "4.2 so far, game on",
        },
      ],
    },
    cautions: [
      "Games on now, counted at the points so far and the share of each projection for the " +
        "time left, which is rough: Late Show (WR, MIA). Run this again once they end.",
    ],
  },
  survival: null,
  skipped: null,
  notes: [
    "Your opponent's lineup counts as it is set now.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The Matchup tab of a made-up league that cuts the lowest score each week. */
export const survivalPage: MatchupPage = {
  ...matchupPage,
  league: { ...league, record: null },
  matchup: null,
  survival: {
    headline: [
      "Chance to survive this week's cut: 7% with your lineup as set, >99% with the start/sit " +
        "changes.",
      "Projected score: 55.6 ± 0.8 as set and 65.6 ± 0.9 with the changes.",
      "4 teams are left, and the lowest score this week is cut.",
    ],
    chance: 0.068,
    chance_text: "7%",
    recommended_chance: 0.9995,
    recommended_chance_text: ">99%",
    changes: [{ text: "Start Tad Ender (TE, DET) at FLEX, which is empty now (+9.9)", room: [] }],
    risk: [
      "No bench player raises the chance to survive the cut by 0.5 percentage points or more, " +
        "so the lineup with the most expected points also gives the best chance.",
    ],
    table_lead:
      "Each team left, with its projected score as set and its chance to have the lowest score " +
      "this week:",
    table: {
      header: ["Team", "Points", "+/-", "Lowest"],
      rows: [
        ["Synthetic Squad (you)", "55.6", "0.8", "93%"],
        ["Third Team", "57.5", "0.9", "5%"],
        ["Rival Squad", "58.0", "0.9", "2%"],
        ["Fourth Team", "75.7", "0.9", "<1%"],
      ],
    },
    mine: {
      team_name: "Synthetic Squad",
      title: "Your starters as set",
      points: 55.6,
      spread: 0.8,
      starters: [
        {
          slot: "QB",
          player: player("Quinn Backer", {
            position: "QB",
            team: "KC",
            game: "DAL",
            points: 18.2,
            spread: 0.3,
          }),
          points: 18.2,
          spread: 0.3,
          label: "",
        },
        { slot: "FLEX", player: null, points: 0, spread: null, label: "" },
      ],
    },
    cautions: [
      "Sleeper lists Rival Squad as your opponent this week. This league cuts the lowest score " +
        "of all the teams left, so that game is left out.",
      "In a league that cuts the lowest score each week, the chance to survive is the chance " +
        "that your score is not the lowest of the teams left.",
    ],
  },
};

/**
 * The Matchup tab of a made-up best-ball league that cuts the lowest score each week, where each
 * team scores its best lineup of the week and nobody sets a lineup.
 */
export const bestBallSurvivalPage: MatchupPage = {
  ...survivalPage,
  survival: {
    headline: [
      "Chance to survive this week's cut: >99%, with each team scoring its best lineup of the " +
        "week.",
      "Projected score: 65.7 ± 0.9.",
      "4 teams are left, and the lowest score this week is cut.",
    ],
    chance: 0.9999,
    chance_text: ">99%",
    recommended_chance: null,
    recommended_chance_text: "",
    changes: [],
    risk: ["Sleeper sets the lineup itself in a best-ball league, so there is nothing to choose."],
    table_lead:
      "Each team left, with the projected score of its best lineup and its chance to have the " +
      "lowest score this week:",
    table: {
      header: ["Team", "Points", "+/-", "Lowest"],
      rows: [
        ["Third Team", "57.5", "0.9", "67%"],
        ["Rival Squad", "58.0", "0.8", "33%"],
        ["Synthetic Squad (you)", "65.7", "0.9", "<1%"],
        ["Fourth Team", "75.7", "0.9", "<1%"],
      ],
    },
    mine: {
      team_name: "Synthetic Squad",
      title: "Your players who can score",
      points: 74.3,
      spread: 1.0,
      starters: [
        {
          slot: "QB",
          player: player("Quinn Backer", {
            position: "QB",
            team: "KC",
            game: "DAL",
            points: 18.2,
            spread: 0.3,
          }),
          points: 18.2,
          spread: 0.3,
          label: "",
        },
        {
          slot: "TE",
          player: player("Tad Ender", { position: "TE", team: "DET", game: "GB", points: 9.9 }),
          points: 9.9,
          spread: 0.3,
          label: "",
        },
      ],
    },
    cautions: [
      "In a best-ball league Sleeper starts each team's highest-scoring lineup once the week is " +
        "over.",
      "In a league that cuts the lowest score each week, the chance to survive is the share of " +
        "those runs in which your best lineup does not score the least of the teams left.",
    ],
  },
};

export const playoffsPage: PlayoffsPage = {
  league,
  season: 2026,
  week: 15,
  generated: "2026-12-19T15:00:00Z",
  race: null,
  race_skipped: null,
  playoffs: {
    headline: [
      "Chance to win the title: 18%. Chance to reach the final: 41%.",
      "Next: round 2, in week 16, against Rival Squad (56%) or Third Team (44%). Chance to win " +
        "it: 41%.",
    ],
    table_lead:
      "Each team that can still win it, with its chance to reach the final and to win it:",
    table: {
      header: ["Team", "Final", "Title"],
      rows: [
        ["Top Seed", "62%", "34%"],
        ["Fourth Team", "38%", "19%"],
        ["Synthetic Squad (you)", "41%", "18%"],
        ["Rival Squad", "33%", "16%"],
        ["Third Team", "26%", "13%"],
      ],
    },
    bracket_lead: "Each match on the way to the title:",
    bracket: [
      "Round 1, in weeks 14 and 15: Synthetic Squad (you) beat Sixth Team, 241.30 to 230.12.",
      "Round 1, in weeks 14 and 15: Rival Squad against Third Team, 118.40 to 120.02 so far, " +
        "from week 14. Chance to win it: Rival Squad 56%, Third Team 44%.",
      "Round 2, in weeks 16 and 17: Synthetic Squad (you) against Rival Squad or Third Team. " +
        "Chance to win it: Synthetic Squad (you) 41%, Rival Squad 33%, Third Team 26%.",
    ],
    cautions: ["A round over two weeks goes to the team that scores more over both of them."],
  },
  skipped: null,
  notes: [
    "The chance to win the title follows each team through the bracket.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

export const notice: Notice = {
  lines: [
    "This is a made-up project. It is not affiliated with anyone.",
    "For people aged 21 and over. Call 1-800-GAMBLER.",
  ],
};

export const settings: Settings = {
  version: "0.1.0",
  sleeper_username: "test_manager",
  odds_api_key_set: false,
  credits: ["Leagues, rosters and trending adds: Sleeper."],
  login_required: false,
  login: "The service listens on this computer only, so it asks for no password.",
  notifications: {
    key: null,
    text: "This service has no key to sign notifications with, so they cannot be turned on. `sportstools push-key` makes one; see the Fantasy Football guide's Lineup alerts section.",
    devices: 0,
  },
  services: [],
};

/** The settings of a service on a server, one of whose watches has stopped. */
export const settingsWithServices: Settings = {
  ...settings,
  services: [
    {
      name: "Backup",
      text: "The last backup was made at Wed Dec 16, 10:00 PM EST.",
      flagged: false,
    },
    {
      name: "Lineup alerts",
      text: "The lineup alerts' watch seems to have stopped: it last looked at Thu Dec 17, 4:00 AM EST, and should have looked again by Thu Dec 17, 4:30 AM EST. On the server, `docker compose logs alerts-watch` shows why.",
      flagged: true,
    },
  ],
};

/** The public half of a made-up key for notifications: 65 bytes, as P-256's are. */
export const pushKey = `B${"A".repeat(86)}`;

/** The settings of a service with a key for notifications, which no device has turned on. */
export const settingsWithPush: Settings = {
  ...settings,
  notifications: {
    key: pushKey,
    text: "Each device that turns notifications on here gets the lineup alerts before each round of kickoffs while `sportstools alerts --watch` runs, and each league's week in one digest before the week's first game while `sportstools digest --watch` runs, as the alerts-watch and digest-watch services do on the server. Those two also send one when a backup or a watch needs a look. No device has them on.",
    devices: 0,
  },
};

/** The settings of a service on the owner's network, which asks for the password. */
export const settingsOnNetwork: Settings = {
  ...settings,
  login_required: true,
  login: "Logged in on this device until Sat Jan 16 2027, 12:00 PM UTC. A login lasts 30 days.",
};

/** What the service says when a device without a session asks for a page. */
export const notLoggedIn =
  "This service is on your network, so it asks for a password. Log in with the one set with `sportstools password` on the computer it runs on.";

/** The same from a service on a server, behind a proxy. */
export const notLoggedInOnServer =
  "This service is on a server, so it asks for a password. Log in with the one set with `sportstools password`, whose hash is in the server's settings.";

/** A line of a report with the lines under it, each of which may have lines of its own. */
export function item(text: string, ...items: (string | Item)[]): Item {
  return {
    text,
    items: items.map((under) => (typeof under === "string" ? item(under) : under)),
  };
}

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";

// What every form that logs a recommended bet says first.
const RECORDS_ONLY =
  "Place the bet yourself in the sportsbook's app first. This only records it in your bet log: it places no bet and reaches no sportsbook. If the app gave you other odds or another stake, change them here.";

/** The promotions page as it opens: nothing has read a price yet. */
export const promosUnread: PromosPage = {
  heading: "Promotions",
  promotions: [
    item(
      "Sunday boost: FanDuel 50% profit boost, stake up to $25.00",
      "Expires Sun Dec 20, 1:00 PM EST",
      "Limits: odds of -200 or longer",
    ),
  ],
  entered: ["Sunday boost"],
  remarks: [],
  notes: ["Each promotion's own terms apply, and the tool checks only the limits entered with it."],
  prices: {
    read: false,
    lines: [
      "No prices have been read yet.",
      "Reading them costs 20 of this month's credits at The Odds API.",
    ],
    can_read: true,
    credits: 20,
    per_game: 0,
  },
  same_game: [],
  plays: [],
  not_logged: [],
  log_unread: null,
};

/** The same page once the button has read prices. */
export const promosRead: PromosPage = {
  heading: "Promotions at Thu Dec 17, 7:00 AM EST",
  promotions: [
    item(
      "Sunday boost: FanDuel 50% profit boost, stake up to $25.00",
      "Expires Sun Dec 20, 1:00 PM EST",
      item(
        "Best play:",
        item(
          "Dallas Cowboys moneyline +150 at FanDuel",
          "Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST",
          "Fair chance 41.2% from 6 books. Price seen 2 min ago.",
        ),
        "Stake: $25.00",
        "Expected value: $4.10",
      ),
      item("With a hedge, on the same bet:", "Hedge: $31.25 on Kansas City Chiefs moneyline -160 at DraftKings. Price seen 2 min ago."),
    ),
    item("Parlay cover: DraftKings insurance on a parlay of 3 legs", "No hedge is worked out for a parlay."),
    item(
      "Two-leg boost: FanDuel 50% boost on a parlay of 2 legs",
      item(
        "Same-game parlays to look up in the app: the book sets its own price for these, which the tool cannot see.",
        item(
          "1. Kansas City Chiefs -6.5 + Under 47.5",
          "Dallas Cowboys at Kansas City Chiefs, Sun Dec 20, 1:00 PM EST",
          "Fair chance 26.1%. Apart, the legs make +269. Worth taking at +219 or longer. Prices seen 2 min ago.",
        ),
      ),
    ),
  ],
  entered: ["Sunday boost", "Parlay cover", "Two-leg boost"],
  remarks: ["1 promotion has expired and is left out."],
  notes: [
    "Expected value is the average profit in dollars if the same bet were made many times.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
  ],
  prices: {
    read: true,
    lines: ["Prices read 2 min ago.", "The Odds API: 480 credits left this month."],
    can_read: true,
    credits: 0,
    per_game: 0,
  },
  same_game: [
    { section: 2, promotion: "Two-leg boost", number: 1, pair: "Kansas City Chiefs -6.5 + Under 47.5", games: ["first-game"], version: "5a6b7c8d9e0f1a2b", logged: null },
  ],
  plays: [
    {
      section: 0,
      line: 1,
      promotion: "Sunday boost",
      kind: "play",
      bet: "Dallas Cowboys moneyline at FanDuel",
      version: "0123456789abcdef",
      odds: "+150",
      stake: "25.00",
      says: [
        RECORDS_ONLY,
        "It is logged with its 50% profit boost, so give the odds as they are before the boost.",
      ],
      logged: null,
    },
    {
      section: 0,
      line: 2,
      promotion: "Sunday boost",
      kind: "hedge",
      bet: "Kansas City Chiefs moneyline at DraftKings",
      version: "fedcba9876543210",
      odds: "-160",
      stake: "31.25",
      says: [RECORDS_ONLY, "It is logged as an ordinary bet of your own money: a hedge has no promotion."],
      logged: null,
    },
  ],
  not_logged: [],
  log_unread: null,
};

/** The first promotion's play above, logged at +145 for $20. */
export const playLogged: BetChanged = {
  lines: [
    item(
      "Logged bet #5: Dallas Cowboys moneyline +145 with a 50% profit boost at FanDuel, $20.00 to win $43.50",
      "Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST",
    ),
    item(
      "Press Read closing prices on the Bets page within an hour of kickoff to read its closing price.",
    ),
  ],
};

/** A price checked for the same-game parlay above, and worth taking. */
export const sameGameWorth: SameGameCheck = {
  lines: [
    item(
      "Two-leg boost: FanDuel 50% boost on a parlay of 2 legs",
      "Kansas City Chiefs -6.5 + Under 47.5, offered at +300",
      "Stake: $6.67, with the 50% boost",
      "Expected value: $1.42",
      "Worth taking at this price.",
    ),
  ],
  worth_taking: true,
  version: "5a6b7c8d9e0f1a2b",
  log: {
    text: "If you place it, log it with:",
    command:
      "uv run sportstools bets add --book fanduel --event 'Dallas Cowboys at Kansas City Chiefs' --kickoff 2026-12-20T13:00 --market parlay --legs 2 --pick 'Kansas City Chiefs -6.5 + Under 47.5' --odds +300 --boost 50 --boost-cap 10 --stake 6.67 --note 'same-game parlay for Two-leg boost'",
    odds: "+300",
    stake: "6.67",
    says: [
      RECORDS_ONLY,
      "It is logged with its 50% profit boost (at most $10.00 extra), so give the odds as they are before the boost.",
    ],
  },
  logged: null,
};

/** The parlay above, logged from the page. */
export const sameGameLogged: BetChanged = {
  lines: [
    item(
      "Logged bet #4: Kansas City Chiefs -6.5 + Under 47.5 (parlay) +300 with a 50% profit boost (at most $10.00 extra) at FanDuel, $6.67 to win $30.01",
      "Dallas Cowboys at Kansas City Chiefs, Sun Dec 20, 1:00 PM EST",
    ),
    item(
      "It will not get a closing price. Two of its legs are on one game. A book prices a same-game parlay as a whole, so the closes of its legs do not make its closing price.",
    ),
  ],
};

/** The same parlay at a price too short to take. */
export const sameGameShort: SameGameCheck = {
  lines: [
    item(
      "Two-leg boost: FanDuel 50% boost on a parlay of 2 legs",
      "Kansas City Chiefs -6.5 + Under 47.5, offered at +150",
      "Not worth taking: the price is shorter than +219, so it loses money on average even with the boost.",
    ),
  ],
  worth_taking: false,
  version: "5a6b7c8d9e0f1a2b",
  log: null,
  logged: null,
};

export const smartBetsUnread: SmartBetsPage = {
  heading: "Smart bets",
  sport: "americanfootball_nfl",
  sports: [
    { key: "americanfootball_nfl", name: "NFL" },
    { key: "basketball_nba", name: "NBA" },
    { key: "basketball_ncaab", name: "College basketball" },
  ],
  summary: [],
  bets: [],
  to_log: [],
  notes: [
    "The edges are small estimates. Most posted prices lose money on average, and a list with nothing on it is the usual result.",
    HELPLINE,
  ],
  prices: {
    read: false,
    lines: ["No prices have been read yet.", "Reading them costs 1 of this month's credits."],
    can_read: true,
    credits: 1,
    per_game: 0,
  },
};

export const smartBetsRead: SmartBetsPage = {
  heading: "Smart bets for the NFL at Thu Dec 17, 7:00 AM EST",
  sport: "americanfootball_nfl",
  sports: [
    { key: "americanfootball_nfl", name: "NFL" },
    { key: "basketball_nba", name: "NBA" },
    { key: "basketball_ncaab", name: "College basketball" },
  ],
  summary: [
    "1 price at FanDuel, DraftKings and BetMGM beats the fair price by 2% or more, in 2 upcoming games.",
    "Stakes are 25% of the Kelly amount on a bankroll of $500.00, with at most $25.00 on one game. Together they come to $6.20.",
  ],
  bets: [
    item(
      "1. Dallas Cowboys +3.5 -105 at DraftKings",
      "Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST",
      "Fair chance 53.9% from 8 books, which is a fair price of -117. Price seen 3 min ago.",
      "Estimated edge: 5.2%, or $5.20 for each $100 staked.",
      "Stake: $6.20, which is 25% of the Kelly amount.",
    ),
  ],
  to_log: [
    {
      bet: "Dallas Cowboys +3.5 at DraftKings (Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST)",
      version: "0a1b2c3d4e5f6071",
      odds: "-105",
      stake: "6.20",
      says: [
        "Place the bet yourself in the sportsbook's app first. This only records it in your bet log: it places no bet and reaches no sportsbook. If the app gave you other odds or another stake, change them here.",
        "It is logged as an ordinary bet of your own money.",
      ],
      logged: null,
    },
  ],
  notes: [
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
    HELPLINE,
  ],
  prices: {
    read: true,
    lines: ["Prices read 3 min ago.", "The Odds API: 479 credits left this month."],
    can_read: true,
    credits: 0,
    per_game: 0,
  },
};

/** Another sport's page, before its prices are read: it costs more than the NFL's. */
export const smartBetsBasketball: SmartBetsPage = {
  ...smartBetsUnread,
  heading: "Smart bets for the NBA at Thu Dec 17, 7:00 AM EST",
  sport: "basketball_nba",
  summary: [
    "The chance of a push, when the result lands exactly on the line and the stake comes back, has been measured for the NFL only. An edge on a whole-number spread or total for the NBA does not count it, and is a little high.",
  ],
  prices: {
    read: false,
    lines: ["No basketball prices have been read yet.", "A new read costs 3 credits of The Odds API."],
    can_read: true,
    credits: 3,
    per_game: 0,
  },
};

const PRICE_MARKETS = [
  { key: "h2h", name: "Moneyline", picks: [], line: false, player: false, credits: 1 },
  { key: "spreads", name: "Spread", picks: [], line: true, player: false, credits: 2 },
  { key: "totals", name: "Total", picks: ["Over", "Under"], line: true, player: false, credits: 2 },
];
const ANOTHER_PROP = {
  key: "",
  name: "Another player prop",
  picks: ["Over", "Under", "Yes", "No"],
  line: true,
  player: true,
  credits: 2,
};

/** The form that checks a price, before anything is typed in it. */
export const checkPrice: CheckPricePage = {
  heading: "Check a price",
  lines: ["Type in a price that a sportsbook's app shows you.", "Opening this page reads no prices."],
  can_check: true,
  sports: [
    {
      key: "americanfootball_nfl",
      name: "NFL",
      markets: [
        ...PRICE_MARKETS,
        {
          key: "player_pass_yds",
          name: "Passing yards",
          picks: ["Over", "Under"],
          line: true,
          player: true,
          credits: 2,
        },
        {
          key: "player_anytime_td",
          name: "Anytime touchdown",
          picks: ["Yes", "No"],
          line: false,
          player: true,
          credits: 1,
        },
        ANOTHER_PROP,
      ],
    },
    { key: "baseball_mlb", name: "MLB", markets: [...PRICE_MARKETS, ANOTHER_PROP] },
  ],
  notes: ["Every bet is placed by you, by hand.", HELPLINE],
};

/** What the service says of a made-up price worth a stake. */
export const priceChecked: PriceCheck = {
  answer: {
    text: "Worth a stake: Kansas City Chiefs -3 +104 at Fanatics",
    items: [
      { text: "Stake: $0.96, which is 25% of the Kelly amount.", items: [] },
      { text: "Estimated edge: 1.8%, or $1.80 for each $100 staked.", items: [] },
    ],
  },
  to_log: {
    bet: "Kansas City Chiefs -3 at Fanatics (Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST)",
    version: "0123456789abcdef",
    odds: "+104",
    stake: "0.96",
    says: ["Place the bet yourself in the sportsbook's app first."],
    logged: null,
    takes: {
      sport: "americanfootball_nfl",
      event_id: "made-up-game",
      book: "fanatics",
      market: "spreads",
      pick: "Kansas City Chiefs",
      player: null,
      point: -3,
      namesakes: [],
      checked: "2026-12-10T16:00:00-05:00",
    },
  },
  notes: ["This read used 1 credit of The Odds API.", HELPLINE],
};

/** What the form that corrects a bet starts from: $10.00 at FanDuel, but for `changes`. */
export function betDetails(changes: Partial<BetDetails> = {}): BetDetails {
  return {
    book: "fanduel",
    pick: "Chiefs",
    player: "",
    point: "",
    odds: "-110",
    stake: "10.00",
    boost: "",
    boost_cap: "",
    bonus_bet: false,
    placed_day: "2026-12-13",
    placed_time: "11:00",
    note: "",
    takes_player: false,
    takes_line: false,
    closing: null,
    ...changes,
  };
}

export const betsPage: BetsPage = {
  heading: "Bet log: 3 bets",
  notice: null,
  sections: [
    item("Results", "2 settled: 1 won, 1 lost", "Staked $30.00, returned $34.50, profit $4.50"),
    item("Closing-line value", "1 of 2 beat the closing price"),
  ],
  open: "1 bet is open, with $10.00 at stake.",
  closing: {
    lines: ["No open bet that can get a closing price kicks off in the next 60 minutes. The next is bet #3, Sun Dec 20, 1:00 PM EST."],
    can_read: false,
    main: false,
    credits: 0,
    props: false,
    prop_credits: 0,
  },
  bets: [
    {
      id: 3,
      version: "c3a1f0e29b7d4a65",
      open: true,
      settled: null,
      item: item("3. Dallas Cowboys +3.5 -105 at DraftKings", "Placed Thu Dec 17. Stake $10.00. Open."),
      details: betDetails({
        book: "draftkings",
        pick: "Dallas Cowboys",
        point: "+3.5",
        odds: "-105",
        placed_day: "2026-12-17",
        placed_time: "19:42",
        takes_line: true,
      }),
      match: null,
      name_player: false,
    },
    {
      id: 2,
      version: "2b9e7d10a4c3f856",
      open: false,
      settled: { result: "lost", payout: null },
      item: item("2. Over 44.5 -110 at FanDuel", "Placed Sun Dec 13. Stake $20.00. Lost."),
      details: betDetails({
        pick: "Over",
        point: "44.5",
        stake: "20.00",
        note: "Made up",
        takes_line: true,
        closing:
          "Changing the book or pick clears its closing price, which cannot be read again: the " +
          "bet has settled. Correcting the line keeps it, since the book lists one closing line " +
          "for each side of a main spread or total.",
      }),
      match: null,
      name_player: false,
    },
    {
      id: 1,
      version: "10d4e8b2f7a9c635",
      open: false,
      settled: { result: "won", payout: null },
      item: item("1. Green Bay Packers moneyline +130 at FanDuel", "Placed Sun Dec 6. Stake $10.00. Won $13.00."),
      details: betDetails({
        pick: "Green Bay Packers",
        odds: "+130",
        placed_day: "2026-12-06",
        placed_time: "09:15",
      }),
      match: null,
      name_player: false,
    },
  ],
  notes: ["Closing-line value compares the price you took with the last price before kickoff.", HELPLINE],
};

export const noBetsPage: BetsPage = {
  heading: "Bet log",
  notice:
    "There is no bet log at bets.csv yet. Add a bet here, which makes it, or import a file of " +
    "bets with `sportstools bets import`.",
  sections: [],
  open: null,
  closing: null,
  bets: [],
  notes: [HELPLINE],
};

export const bankrollPage: BankrollPage = {
  notice: null,
  sections: [
    item("Bankroll", "Started the month at $500.00", "Now $504.50"),
    item("Limits", "Loss limit: $100.00 a month, $100.00 left", "Maximum stake: $25.00"),
  ],
  notes: [HELPLINE],
};

export const noBankrollPage: BankrollPage = {
  notice: "There is no bankroll file yet. Copy bankroll.example.toml to bankroll.toml to set your rules.",
  sections: [],
  notes: [HELPLINE],
};

export const summaryPage: SummaryPage = {
  year: 2026,
  years: [2025, 2026],
  title: ["Betting results for 2026", "Made-up figures for your own records, not tax advice."],
  sections: [
    item("Totals", "3 bets settled", "Net result: $4.50"),
    item("By book", item("FanDuel", "2 bets, net -$7.00"), item("DraftKings", "1 bet, net $11.50")),
  ],
  remarks: ["1 bet is still open and is not counted."],
  notes: [HELPLINE],
};

export const backtestPage: BacktestPage = {
  run: {
    generated: "2026-12-17T12:00:00Z",
    source: "the app",
    title: "Backtest of the start/sit calls",
    setup: ["Seasons 2024 to 2025, 20 made-up leagues of 12 teams.", "Scoring: half-point PPR."],
    calls_title: "Start/sit calls: 4,321 graded",
    bands: {
      header: ["Stated", "Calls", "Average stated", "Right", "Difference", "Verdict"],
      rows: [
        ["50% to 60%", "2,000", "55.1%", "54.0%", "-1.1 points", "calibrated"],
        ["90% to 100%", "321", "94.0%", "88.0%", "-6.0 points", "too confident"],
        ["All calls", "4,321", "63.2%", "62.5%", "-0.7 points", "calibrated"],
      ],
    },
    chart: [
      { label: "50% to 60%", stated: 0.551, right: 0.54, margin: 0.022 },
      { label: "90% to 100%", stated: 0.94, right: 0.88, margin: null },
    ],
    chart_note: "Each dot is one band of calls, with a bar for its margin of error.",
    scores: ["Brier score: 0.231 (0.250 is a coin flip).", "A line the app has not seen before."],
    accuracy_title: "Projection accuracy: 9,876 player weeks",
    accuracy: {
      header: ["Position", "Players", "Projected", "Scored", "Bias"],
      rows: [
        ["QB", "1,200", "16.1", "15.8", "+0.3"],
        ["RB", "3,000", "9.4", "9.9", "-0.5"],
      ],
    },
    accuracy_note: "Points are fantasy points.",
    notes: ["A backtest grades the past. It does not promise the future."],
    matchups_title: "Chance to win a matchup: 990 games graded",
    matchups: {
      header: ["Chance", "Games", "Average chance", "Won", "Difference", "Verdict"],
      rows: [
        ["50% to 55%", "221", "52.6%", "51.1%", "-1.5 ± 5.5", "in line"],
        ["All games", "990", "63.1%", "61.2%", "-1.9 ± 3.3", "in line"],
      ],
    },
    matchup_scores: ["The favourites were given 63.1% on average and won 61.2% of their games."],
    matchups_note: "Each made-up league's teams play each other in pairs.",
  },
  running: false,
  how: [
    "The backtest replays past seasons and grades the calls the tool would have made.",
    "A run reads no league of yours and spends no credits. For other seasons, run " +
      "`sportstools backtest` with its options.",
  ],
};

export const noBacktestPage: BacktestPage = { run: null, running: false, how: backtestPage.how };

/** The made-up league's draft with the user on the clock. */
export const draft: Draft = {
  draft_id: "900000000000000009",
  status: "The 2026 draft (snake, 2 teams, 3 rounds): under way, 3 of 6 picks made.",
  clock: [
    "On the clock: pick 2.02 (4 overall), Synthetic Squad.",
    "Your pick: 2.02 (4 overall). You are on the clock.",
  ],
  on_the_clock: true,
  yours_title: "Your picks",
  yours: ["1.02 Wire Wonder (WR, DET)"],
  latest_title: "Latest picks",
  latest: [
    "2.01 Third Choice (RB, SEA), Rival Manager",
    "1.02 Wire Wonder (WR, DET), Synthetic Squad",
    "1.01 Sore Catcher (WR, BUF) [Out], Rival Manager",
  ],
  best_title: "Best still there",
  best: {
    header: ["", "Player", "Points", "Value", "Plays", "Adds"],
    rows: [
      ["1", "Spare Back (RB, GB)", "17.0", "+17.0", "2 wk", "+2.1"],
      ["2", "Deep Reserve (TE, MIA)", "11.6", "+11.6", "3 wk", "+0.0"],
    ],
  },
  left_out: ["Not ranked: 1 rookie who has yet to play, with no value."],
  valued: 7,
};

/** Every league's drafts: one under way, and a league with no team of the user's. */
export const draftPage: DraftPage = {
  top: 2,
  read: "Read from Sleeper at Thu Dec 17, 7:00 AM EST.",
  following:
    "This page reads each draft again every 30 seconds while it is on your screen, until every " +
    "draft is over.",
  again: 30,
  leagues: [
    {
      league,
      reason: null,
      lead: ["Values for weeks 15 to 17, with 2 teams."],
      drafts: [draft],
      unordered: ["Not followed: the 2026 auction draft, whose picks go in no set order."],
    },
    {
      league: {
        ...league,
        league_id: "800000000000000002",
        name: "Commissioner Only",
        team_name: null,
        record: null,
      },
      reason: "You have no team in this league.",
      lead: [],
      drafts: [],
      unordered: [],
    },
  ],
  notes: [
    "The players still there are ranked by each league's values, as the league's Values tab " +
      "gives them, but with every week up to the league's last counted, whether or not it can " +
      "still bring your team first, second or third place.",
  ],
};

/** The same once the draft is over, when nothing is left to follow. */
export const endedDraftPage: DraftPage = {
  ...draftPage,
  following: "Every draft followed is over.",
  again: null,
  leagues: draftPage.leagues.slice(0, 1).map((found) => ({
    ...found,
    drafts: [
      {
        ...draft,
        status: "The 2026 draft (snake, 2 teams, 3 rounds): over, 6 of 6 picks made.",
        clock: [],
        on_the_clock: false,
        best: null,
        left_out: [],
      },
    ],
  })),
};

/** What rides on each game in the made-up week: one game, one player twice, one bet apart. */
export const exposurePage: ExposurePage = {
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  heading:
    "Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the " +
    "bets stand",
  remarks: ["Open bets: 2, with $30.00 of your own money on them."],
  sections: [
    {
      title: "Games still to finish",
      items: [
        item(
          "DAL at KC, Sun Dec 20, 1:00 PM EST",
          item(
            "For you: 37.5 points to come",
            "Quinn Backer (QB, KC): 19.5 in Synthetic League and 18.0 in Second League",
          ),
          item("Against you: 12.0 points to come", "Rival Back (RB, KC): 12.0 in Synthetic League"),
          item(
            "Open bets: $20.00 of your own money, to win $18.18",
            "#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00",
          ),
        ),
        item(
          "BUF at MIA, on now",
          item(
            "For you: 7.5 points to come",
            "Late Show (WR, MIA): 4.2 scored and 7.5 to come in Synthetic League",
          ),
        ),
      ],
    },
    {
      title: "Players in more than one lineup or bet",
      items: [
        item(
          "Quinn Backer (QB, KC): for you in Synthetic League (19.5) and Second League (18.0)",
        ),
      ],
    },
    {
      title: "Open bets on no game above",
      items: [
        item(
          "#2 open: Chiefs ML + Bills ML (parlay) +250 at DraftKings, $10.00",
          "Parlay: Chiefs and Bills. Placed Thu Dec 17, 7:00 AM EST.",
        ),
      ],
    },
    {
      title: "Leagues left out",
      items: [item("Commissioner Only: You have no team in this league.")],
    },
  ],
  notes: [
    "Your lineups and your opponents' count as they are set now. Each league's Lineup tab may " +
      "change yours.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The made-up week's digest: a warning before its leagues, and two leagues. */
export const digestPage: DigestPage = {
  season: 2026,
  week: 15,
  generated: "2026-12-17T07:00:00-05:00",
  title: "Week 15: 1 change to make, 1 lineup alert",
  about:
    "Worked out at Thu Dec 17, 7:00 AM EST for this page, so its figures may be newer than a " +
    "notification's.",
  warnings: [
    "WARNING: The injury statuses may be out of date, so each confidence assumes that every " +
      "player shown as able to play does play.",
  ],
  leagues: [
    {
      league_id: league.league_id,
      name: league.name,
      text:
        "1 change to make (+9.9 points). Chance to win: 7% with your lineup as set, >99% with " +
        "the start/sit changes. Chance to win the title: 7%. You are in the final. 1 lineup alert.",
    },
    {
      league_id: "800000000000000003",
      name: "Second Synthetic League",
      text: "No changes to make.",
    },
  ],
  notes: [
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The made-up week's alerts: a slot nobody starts in, a starter who may sit, a league skipped. */
export const alertsPage: AlertsPage = {
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  heading: "Lineup alerts for week 15 of 2026: 2 to look at",
  teams: [
    {
      league,
      alerts: [
        {
          slot: "FLEX",
          certain: true,
          message: "Nobody starts here.",
          remedy: "You could start: Tad Ender (TE, DET), Last Man (WR, DAL).",
        },
        {
          slot: "WR",
          certain: false,
          message:
            "Flex Option is listed Questionable: check that he is active before kickoff. His " +
            "game kicks off Sun Dec 20, 1:00 PM EST.",
          remedy: "If he sits, you could start: Last Man (WR, DAL).",
        },
      ],
      remark: null,
    },
    { league: noTeam, alerts: [], remark: "You have no team in this league." },
  ],
  notes: [
    "Injury statuses come from Sleeper's player list as of Thu Dec 17, 7:00 AM EST. It is " +
      "fetched at most once a day, as Sleeper asks, so check the latest news before kickoff.",
    "A starter whose game has kicked off is locked, so he is not checked.",
    "The league's Lineup tab says which bench player to start, from the projections.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The made-up league a week before its playoffs, with the user's team outside the bracket. */
export const racePage: PlayoffsPage = {
  ...playoffsPage,
  week: 14,
  race: {
    headline: [
      "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%.",
      "3 of 8 teams make it, after the games of week 14.",
    ],
    table_lead: "Each team's record and points, with its chance to make the playoffs and of a bye:",
    table: {
      header: ["Team", "Record", "Points", "Playoffs", "Bye"],
      rows: [
        ["Top Seed", "10-3", "1548.90", "100%", "90%"],
        ["Rival Squad", "8-5", "1466.68", "81%", "8%"],
        ["Third Team", "7-6", "1398.28", "70%", "0%"],
        ["Synthetic Squad (you)", "7-5-1", "1326.40", "49%", "2%"],
        ["Fifth Team", "6-7", "1300.00", "<1%", "0%"],
        ["Sixth Team", "5-8", "1250.00", "0%", "0%"],
        ["Seventh Team", "4-9", "1200.00", "0%", "0%"],
        ["Eighth Team", "2-11", "1100.00", "0%", "0%"],
      ],
    },
  },
  playoffs: {
    headline: ["Chance to win the title: 9%. Chance to reach the final: 21%."],
    table_lead: "Each team that can still win it, with its chance to reach the final and to win it:",
    table: {
      header: ["Team", "Final", "Title"],
      rows: [
        ["Top Seed", "74%", "45%"],
        ["Rival Squad", "52%", "28%"],
        ["Third Team", "37%", "15%"],
        ["Synthetic Squad (you)", "21%", "9%"],
        ["Fifth Team", "16%", "3%"],
      ],
    },
    bracket_lead: "Each match on the way to the title:",
    bracket: [],
    cautions: [
      "The playoffs start in week 15. The chance to win the title takes in every bracket the " +
        "games before then may seed, each as often as the runs of those games seed it.",
    ],
  },
  skipped: null,
};

/**
 * The Playoffs tab of a made-up league that cuts the lowest score each week, in the days after
 * week 14's cut, with four teams left.
 */
export const lastTeamPage: PlayoffsPage = {
  ...playoffsPage,
  league: { ...league, record: null },
  week: 14,
  race: {
    headline: [
      "Chance to be the last team left: 12%.",
      "Chance to survive week 15's cut: 64%. 4 teams are left and one is cut each week, so the " +
        "last two play in week 17.",
      "Sleeper has made week 14's cut, so the chances are from week 15. Until Sleeper's week " +
        "moves on to it, each team counts in it with the lineup the start/sit engine would set, " +
        "as in the weeks after it.",
    ],
    table_lead:
      "Each team left, with its points so far and its chance to survive week 15's cut and to be " +
      "the last team left:",
    table: {
      header: ["Team", "Points", "Week 15", "Last left"],
      rows: [
        ["Fourth Team", "1512.40", ">99%", "61%"],
        ["Rival Squad", "1466.68", "82%", "18%"],
        ["Synthetic Squad (you)", "1450.62", "64%", "12%"],
        ["Third Team", "1398.28", "54%", "9%"],
      ],
    },
  },
  playoffs: null,
  skipped: null,
  notes: [
    "In a league that cuts the lowest score each week, the chance to survive the next cut is " +
      "the one the matchup gives, worked out exactly outside a best-ball league.",
    "These figures are estimates. The Backtest page checks the start/sit calls against past " +
      "seasons, and not this chance.",
  ],
};

/**
 * The Playoffs tab of a made-up best-ball league that cuts the lowest score each week, whose
 * next cut counts each team's best lineup of the week.
 */
export const bestBallLastTeamPage: PlayoffsPage = {
  ...lastTeamPage,
  week: 15,
  race: {
    headline: [
      "Chance to be the last team left: 31%.",
      "Chance to survive week 15's cut: >99%. 4 teams are left and one is cut each week, so the " +
        "last two play in week 17.",
      "Sleeper starts each team's highest-scoring lineup in a best-ball league, so the chance to " +
        "survive week 15's cut is not worked out exactly: each team's players are drawn 5,000 " +
        "times from a fixed seed, as for the matchup, and each team scores its best lineup of " +
        "the draws.",
      "Later weeks count each team with the lineup the start/sit engine would set, not its best " +
        "lineup of the week, which undercounts every team, and most of all a team with a deep " +
        "bench.",
    ],
    table_lead:
      "Each team left, with its points so far and its chance to survive week 15's cut and to be " +
      "the last team left:",
    table: {
      header: ["Team", "Points", "Week 15", "Last left"],
      rows: [
        ["Fourth Team", "1512.40", ">99%", "52%"],
        ["Synthetic Squad (you)", "1450.62", ">99%", "31%"],
        ["Rival Squad", "1466.68", "67%", "11%"],
        ["Third Team", "1398.28", "33%", "6%"],
      ],
    },
  },
};

/** How each week after the next cut counts in the made-up league of `lastTeamPage`. */
const stillIn =
  "This league cuts the lowest score each week, so each week after week 15 counts at the " +
  "chance your team is still in then: 64% in week 16 and 41% in week 17.";

/** That league's Waivers tab, with one target whose later weeks count at those chances. */
export const cuttingWaiversPage: WaiversPage = {
  ...waiversPage,
  league: { ...league, record: null },
  waivers: {
    heading: "Waiver targets for weeks 15 to 17",
    intro:
      "The points each move adds to your best lineup with the moves above it made, and the " +
      "probability that it adds any.",
    targets: [
      {
        player: player("Spare Back", { position: "RB", team: "GB", game: "@DET" }),
        drop: null,
        gain: 3.08,
        chance: 0.82,
        chance_text: "82%",
        later: 0,
        stash: false,
        verdict: "+3.1 points, 82% to add points",
        trending: false,
        reasons: [
          "Week 15: starts at RB for a projected 7.0 points, and Rush Carrier leaves your lineup " +
            "(+1.5).",
          "Week 16: starts at RB for a projected 7.0 points, and Rush Carrier leaves your lineup " +
            "(+1.5). At the 64% chance your team is still in then, it counts +1.0.",
          "Week 17: starts at RB for a projected 7.0 points, and Rush Carrier leaves your lineup " +
            "(+1.5). At the 41% chance your team is still in then, it counts +0.6.",
        ],
      },
    ],
    no_move: null,
    keeper_note: stillIn,
    watched: [],
  },
};

/** That league's Trade tab, where each team's later weeks count at its own chance. */
export const cuttingTrade: TradePage = {
  ...tradePage,
  league: { ...league, record: null },
  trade: {
    lead: [
      "A trade with Rival Manager, counted over weeks 15 to 17.",
      "You give Rush Carrier (RB, DAL).",
      "You get Wire Wonder (WR, DET).",
      "Each week after week 15 counts at each team's chance to still be in then: yours from 64% " +
        "in week 16 to 41% in week 17, Rival Manager's from 80% to 68%. A trade's own effect on " +
        "either team's chance to survive is not counted.",
    ],
    verdict: "Worth making: it clearly adds points to your lineups.",
    yours: {
      heading: "For you: +5.1 points, 80% to add points.",
      lines: [
        "Week 15: +2.5. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).",
        "Week 16: +2.5. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL). At the 64% " +
          "chance your team is still in then, it counts +1.6.",
        "Week 17: +2.5. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL). At the 41% " +
          "chance your team is still in then, it counts +1.0.",
      ],
    },
    theirs: {
      heading:
        "For Rival Manager: -6.2 points, 18% to add points. By these projections it costs them.",
      lines: [
        "Week 15: -2.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).",
        "Week 16: -2.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET). At the 80% " +
          "chance their team is still in then, it counts -2.0.",
        "Week 17: -2.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET). At the 68% " +
          "chance their team is still in then, it counts -1.7.",
      ],
    },
    values_title: "Value above a replacement player",
    values: {
      header: ["", "Player", "Value"],
      rows: [
        ["Give", "Rush Carrier (RB, DAL)", "+8.1"],
        ["Get", "Wire Wonder (WR, DET)", "+13.2"],
      ],
    },
    values_lines: ["In all you give +8.1 and get +13.2, a difference of +5.1."],
  },
};

/**
 * The review of the lineups set in 2026 in the first of two leagues, with an earlier season
 * to choose.
 */
export const reviewPage: ReviewPage = {
  season: 2026,
  seasons: [2026, 2025],
  leagues: [
    { league_id: "800000000000000001", name: "Synthetic League" },
    { league_id: "800000000000000002", name: "Commissioner Only" },
  ],
  league: "800000000000000001",
  finished: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
  week: null,
  title: "Review of the lineups you set in weeks 1 to 14 of 2026",
  source: "Projections: the baseline, an average of each player's recent games.",
  teams: [
    {
      league: {
        league_id: "800000000000000001",
        name: "Synthetic League",
        season: "2026",
        team_name: "Synthetic Squad",
        record: "8-5-1",
      },
      skipped: null,
      summary: [
        item("2 weeks reviewed, from week 5 to week 13."),
        item(
          "The tool's lineups would have scored 134.92, which is 8.50 more than yours. " +
            "That difference is made of:",
          "+8.50 from 1 call between two players who both played.",
        ),
        item("Record: 1-1 as played."),
      ],
      table: {
        header: ["Week", "Yours", "Best", "On bench", "Tool", "Tool - yours", "Result"],
        rows: [
          ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"],
          ["13", "67.42", "67.42", "0.00", "67.42", "+0.00", "Won 67.42 to 50.00"],
        ],
      },
      weeks: [
        item(
          "Week 5",
          item(
            "The tool would have started",
            "Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It stated 55%.",
          ),
        ),
        item("Week 13: you set the best lineup there was, and the tool would have set the same one."),
      ],
    },
  ],
  message: null,
  notes: [
    "A stated percentage is the probability the tool gave that its pick would outscore yours. " +
      "One season of calls is too few to judge those figures by: the Backtest page checks " +
      "them on many more.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The review of the 2026 lineups in the league the user has no team in. */
export const otherLeagueReview: ReviewPage = {
  ...reviewPage,
  league: "800000000000000002",
  teams: [
    {
      league: {
        league_id: "800000000000000002",
        name: "Commissioner Only",
        season: "2026",
        team_name: null,
        record: null,
      },
      skipped: "You have no team in this league.",
      summary: [],
      table: { header: [], rows: [] },
      weeks: [],
    },
  ],
};

const SYNTHETIC = {
  league_id: "800000000000000001",
  name: "Synthetic League",
  season: "2026",
  team_name: "Synthetic Squad",
  record: "8-5-1",
};

const NOT_YOURS = {
  league_id: "800000000000000002",
  name: "Commissioner Only",
  season: "2026",
  team_name: null,
  record: null,
};

const TRADE_COLUMNS = ["Player", "In the lineup", "Weeks started", "Since the trade"];

/** The review of the trades made in 2026. */
export const tradesReview: RosterReviewPage = {
  season: 2026,
  seasons: [2026, 2025],
  title: "Review of your teams' trades in 2026",
  graded: "Graded on weeks 1 to 14.",
  teams: [
    {
      league: SYNTHETIC,
      skipped: null,
      summary: [
        "Your team made 1 trade. The players you got scored 24.00 points in your lineup, and " +
          "the players you gave up 28.00 in the lineups of the teams that got them: -4.00 " +
          "against you.",
      ],
      sections: [
        {
          heading: "Week 1 trade with Rival Manager, graded on weeks 1 to 14.",
          lines: [
            "You got 24.00 points in your lineup from it, and Rival Manager got 28.00 in theirs " +
              "from the players you gave up: -4.00 against you.",
          ],
          tables: [
            {
              title: "You got",
              header: TRADE_COLUMNS,
              rows: [["Wire Wonder (WR)", "24.00", "2 of 14", "266.00"]],
              note: null,
            },
            {
              title: "You gave up",
              header: TRADE_COLUMNS,
              rows: [["Last Man (WR)", "28.00", "14 of 14", "28.00"]],
              note: null,
            },
          ],
          after: ["You sent $10 of waiver budget to Rival Manager."],
        },
      ],
      closing: [],
    },
    { league: NOT_YOURS, skipped: "You have no team in this league.", summary: [], sections: [], closing: [] },
  ],
  message: null,
  notes: [
    "Both measures are results. The tool gave no advice on the trade, so it has nothing of " +
      "its own to compare.",
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

const PICK_COLUMNS = [
  "Pick",
  "Player",
  "Points",
  "Games",
  "Going rate",
  "Against it",
  "Best still on the board at his position",
];

/** The review of the picks made in a keeper league's 2026 draft, one of them traded for. */
export const draftReview: RosterReviewPage = {
  season: 2026,
  seasons: [2026],
  title: "Review of your teams' picks in the 2026 drafts",
  graded: "Graded on weeks 1 to 14.",
  teams: [
    {
      league: SYNTHETIC,
      skipped: null,
      summary: [],
      sections: [
        {
          heading: "A snake draft of 5 rounds and 2 teams.",
          lines: ["Your team made 2 picks."],
          tables: [
            {
              title: null,
              header: PICK_COLUMNS,
              rows: [
                ["1.01", "Wade Receiver (WR)", "245.00", "14", "249.67", "-4.67", "nobody scored more"],
                ["3.02*", "Wire Wonder (WR)", "266.00", "14", "189.00", "+77.00", "nobody scored more"],
              ],
              note: "* made with a pick your team traded for.",
            },
            {
              title: "Picks your team traded away, and what was taken with them",
              header: PICK_COLUMNS,
              rows: [["5.01", "Last Man (WR)", "28.00", "14", "249.67", "-221.67", "nobody scored more"]],
              note: null,
            },
          ],
          after: [],
        },
      ],
      closing: [
        "This is a keeper or dynasty league. A pick there can be worth more than this season, " +
          "which is all that is counted here.",
      ],
    },
  ],
  message: null,
  notes: ["Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). Player ids: DynastyProcess."],
};
