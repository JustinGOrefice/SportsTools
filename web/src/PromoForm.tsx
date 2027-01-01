import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Outline, Prose } from "./components";
import { failure, Field, figure, list, moment, SPORTS, wasLost, words } from "./forms";
import type { PromoChanged } from "./types";

// The form that adds a promotion to the promotions file, as typing a `[[promotion]]` table
// into promos.toml does. Each value goes to the service under the setting's name in the
// file, and the service checks it and says, in the engine's words, what was added or why
// not. Where the file's checks name a setting, a refusal names one of this form's boxes by
// its label, from src/sportstools/api/promo_form.py. A label renamed here is renamed there
// too: tests/api/test_promo_form.py fails until it is.

type Kind =
  | "bonus_bet"
  | "profit_boost"
  | "no_sweat"
  | "deposit_match"
  | "bet_and_get"
  | "parlay_boost"
  | "parlay_insurance"
  | "boosted_price"
  | "early_win"
  | "king_of_the_court";

const KINDS: [Kind, string][] = [
  ["bonus_bet", "Bonus bet"],
  ["profit_boost", "Profit boost"],
  ["no_sweat", "No-sweat bet"],
  ["deposit_match", "Deposit match"],
  ["bet_and_get", "Bet and get"],
  ["parlay_boost", "Parlay boost"],
  ["parlay_insurance", "Parlay insurance"],
  ["boosted_price", "Boosted price"],
  ["early_win", "Early Win"],
  ["king_of_the_court", "King of the Court"],
];

/** The sport a kind is for when the file names none: the NBA for an Early Win, else the NFL. */
function defaultSport(kind: Kind): string {
  return kind === "early_win" ? "basketball_nba" : "americanfootball_nfl";
}

/** The kinds that can be used on a futures bet: who wins a competition. */
const TAKE_FUTURES = new Set<Kind>(["bonus_bet", "profit_boost", "no_sweat"]);

/** The kinds with boxes of their own for their games, in place of a sport, markets and teams. */
const OWN_GAMES = new Set<Kind>(["boosted_price", "king_of_the_court"]);

/** The kinds that can name player prop markets as well as a game's main ones. */
const TAKE_PROPS = new Set<Kind>(["profit_boost", "parlay_boost"]);

/** The kinds that can name a game's alternate spreads and totals as well as its main ones. */
const TAKE_ALTERNATES = new Set<Kind>([...TAKE_PROPS, "bonus_bet", "no_sweat"]);

/** A game's main markets, by the odds provider's names for them. */
const MAIN_MARKETS: [string, string][] = [
  ["h2h", "Moneyline"],
  ["spreads", "Spread"],
  ["totals", "Total"],
];

/**
 * A game's alternate spreads and totals, for the kinds in TAKE_ALTERNATES. Each is read one
 * game at a time, as a prop is.
 */
const ALTERNATE_MARKETS: [string, string][] = [
  ["alternate_spreads", "Alternate spread"],
  ["alternate_totals", "Alternate total"],
];

/** The markets a kind can tick: the main three, and the alternate lines where it takes them. */
function marketChoices(kind: Kind): [string, string][] {
  return TAKE_ALTERNATES.has(kind) ? [...MAIN_MARKETS, ...ALTERNATE_MARKETS] : MAIN_MARKETS;
}

/** The markets a boosted price can be in: a main one, or a player prop typed by its key. */
const BOOSTED_MARKETS: [string, string][] = [...MAIN_MARKETS, ["prop", "Player prop"]];

const PARLAY_TYPES: [string, string][] = [
  ["any", "Any parlay"],
  ["same_game", "Same-game parlays only"],
  ["across_games", "Parlays across games only"],
];

/** The numbers of legs a boost that grows with the legs can be given for. */
const LEG_COUNTS = [2, 3, 4, 5, 6, 7, 8];

/** The sport picked when it is none of SPORTS, typed by its key. */
const ANOTHER = "another";

interface Draft {
  name: string;
  book: "fanduel" | "draftkings";
  kind: Kind;
  /** Whether it is for a futures bet, for a kind that can be. */
  futures: boolean;
  sport: string;
  /** The sport before an Early Win put the NBA in its place, to go back to after it. */
  sportBefore: string;
  /** The sports typed in, when the sport is none of the list. */
  sports: string;
  competition: string;
  /** The main and alternate markets ticked, by their names. */
  markets: string[];
  props: string;
  minOdds: string;
  maxOdds: string;
  games: string;
  /**
   * When things happen, as a day and a time of day in boxes of their own. One box for both
   * would be a `datetime-local`, whose picker closes Chrome on some Android phones.
   */
  fromDay: string;
  fromTime: string;
  toDay: string;
  toTime: string;
  expiresDay: string;
  expiresTime: string;
  terms: string;
  amount: string;
  boost: string;
  maxStake: string;
  maxExtra: string;
  parlays: boolean;
  parlayType: string;
  /** Whether it takes a same-game parlay with legs from other games in one bet. */
  sgpPlus: boolean;
  refund: string;
  refundAs: "bonus_bet" | "cash";
  bonusBetValue: string;
  /** Whether a deposit match's wagering is a multiple of the bonus, or in dollars. */
  byPlaythrough: boolean;
  playthrough: string;
  wagering: string;
  stake: string;
  /** Whether a bet-and-get earns bonus bets, or something else. */
  earnsBonus: boolean;
  bonus: string;
  reward: string;
  rewardValue: string;
  requiresWin: boolean;
  overSeveral: boolean;
  /** Whether a parlay boost grows with the legs. */
  grows: boolean;
  legs: string;
  orMore: boolean;
  /** A boost that grows with the legs: the boost typed for each number of legs. */
  byLegs: Record<number, string>;
  minLegOdds: string;
  odds: string;
  market: string;
  propMarket: string;
  pick: string;
  point: string;
  player: string;
  gameDay: string;
  /** An Early Win's lead, in points. */
  margin: string;
  /** The bonus bets a King of the Court shares out, and how many people are taken to enter. */
  pool: string;
  entrants: string;
}

const EMPTY: Draft = {
  name: "",
  book: "fanduel",
  kind: "bonus_bet",
  futures: false,
  sport: "americanfootball_nfl",
  sportBefore: "americanfootball_nfl",
  sports: "",
  competition: "",
  markets: MAIN_MARKETS.map(([market]) => market),
  props: "",
  minOdds: "",
  maxOdds: "",
  games: "",
  fromDay: "",
  fromTime: "",
  toDay: "",
  toTime: "",
  expiresDay: "",
  expiresTime: "",
  terms: "",
  amount: "",
  boost: "",
  maxStake: "",
  maxExtra: "",
  parlays: false,
  parlayType: "any",
  sgpPlus: false,
  refund: "",
  refundAs: "bonus_bet",
  bonusBetValue: "",
  byPlaythrough: true,
  playthrough: "",
  wagering: "",
  stake: "",
  earnsBonus: true,
  bonus: "",
  reward: "",
  rewardValue: "",
  requiresWin: false,
  overSeveral: false,
  grows: false,
  legs: "",
  orMore: false,
  byLegs: {},
  minLegOdds: "",
  odds: "",
  market: "h2h",
  propMarket: "",
  pick: "",
  point: "",
  player: "",
  gameDay: "",
  margin: "",
  pool: "",
  entrants: "",
};

/** One name alone, or a list of them, as the file takes a sport or a market. */
function oneOrMore(names: string[] | undefined): string | string[] | undefined {
  return names?.length === 1 ? names[0] : names;
}

/** True when ticked, so a box left unticked leaves the file's default. */
function ticked(value: boolean): true | undefined {
  return value ? true : undefined;
}

/**
 * The draft with another kind picked. An Early Win is for the NBA, so picking it picks the
 * NBA too. Picking another kind after it goes back to the sport before, unless one was
 * picked in the meantime, so the NBA it put in place is not sent with the next kind.
 */
function withKind(now: Draft, chosen: Kind): Draft {
  const nba = defaultSport("early_win");
  if (chosen === "early_win" && now.kind !== "early_win") {
    return { ...now, kind: chosen, sport: nba, sportBefore: now.sport };
  }
  if (now.kind === "early_win" && chosen !== "early_win" && now.sport === nba) {
    return { ...now, kind: chosen, sport: now.sportBefore };
  }
  return { ...now, kind: chosen };
}

/** The sport, or sports, a promotion on a game is for. The kind's own is the file's default. */
function sportOf(draft: Draft): string | string[] | undefined {
  if (draft.sport === ANOTHER) return oneOrMore(list(draft.sports));
  return draft.sport === defaultSport(draft.kind) ? undefined : draft.sport;
}

/**
 * The markets a promotion on a game can be used on. All three main ones, and no alternate or
 * prop, is the file's default, which is left to it.
 */
function marketsOf(draft: Draft): string[] | undefined {
  // An Early Win is on moneylines alone, which is its file default.
  if (draft.kind === "early_win") return undefined;
  const props = TAKE_PROPS.has(draft.kind) ? (list(draft.props) ?? []) : [];
  const ticked = (markets: [string, string][]) =>
    markets.map(([market]) => market).filter((market) => draft.markets.includes(market));
  const main = ticked(MAIN_MARKETS);
  const alternates = TAKE_ALTERNATES.has(draft.kind) ? ticked(ALTERNATE_MARKETS) : [];
  if (main.length === MAIN_MARKETS.length && alternates.length === 0 && props.length === 0) {
    return undefined;
  }
  return [...main, ...alternates, ...props];
}

/** Where and when a promotion can be used, and the odds it allows. */
function limits(draft: Draft): Record<string, unknown> {
  if (draft.kind === "boosted_price") {
    return { sport: sportOf(draft), games: list(draft.games), kickoff_to: words(draft.gameDay) };
  }
  const odds = { min_odds: figure(draft.minOdds), max_odds: figure(draft.maxOdds) };
  if (draft.kind === "king_of_the_court") {
    // It is for one whole night of the NBA, which is its file default.
    const night = words(draft.gameDay);
    return { kickoff_from: night, kickoff_to: night, ...odds };
  }
  if (TAKE_FUTURES.has(draft.kind) && draft.futures) {
    return { sport: words(draft.competition), markets: ["outrights"], games: list(draft.games), ...odds };
  }
  return {
    sport: sportOf(draft),
    markets: marketsOf(draft),
    games: list(draft.games),
    kickoff_from: moment(draft.fromDay, draft.fromTime),
    kickoff_to: moment(draft.toDay, draft.toTime),
    ...odds,
  };
}

/** Whether an SGP+ is ticked, which has no box where same-game parlays are left out. */
function takesSgpPlus(draft: Draft): boolean {
  return draft.sgpPlus && draft.parlayType !== "across_games";
}

/** What the kind itself takes: its amount, its boost, its stake and the like. */
function offer(draft: Draft): Record<string, unknown> {
  switch (draft.kind) {
    case "bonus_bet":
      return { amount: figure(draft.amount) };
    case "profit_boost": {
      const parlays = draft.parlays && !draft.futures;
      return {
        boost: figure(draft.boost),
        max_stake: figure(draft.maxStake),
        max_extra: figure(draft.maxExtra),
        parlays: ticked(parlays),
        parlay_type: parlays ? draft.parlayType : undefined,
        sgp_plus: ticked(parlays && takesSgpPlus(draft)),
      };
    }
    case "no_sweat":
      return {
        max_stake: figure(draft.maxStake),
        refund: figure(draft.refund),
        refund_as: draft.refundAs,
        bonus_bet_value: draft.refundAs === "bonus_bet" ? figure(draft.bonusBetValue) : undefined,
      };
    case "deposit_match":
      return {
        amount: figure(draft.amount),
        playthrough: draft.byPlaythrough ? figure(draft.playthrough) : undefined,
        wagering: draft.byPlaythrough ? undefined : figure(draft.wagering),
      };
    case "bet_and_get":
      return {
        stake: figure(draft.stake),
        bonus: draft.earnsBonus ? figure(draft.bonus) : undefined,
        bonus_bet_value: draft.earnsBonus ? figure(draft.bonusBetValue) : undefined,
        reward: draft.earnsBonus ? undefined : words(draft.reward),
        reward_value: draft.earnsBonus ? undefined : figure(draft.rewardValue),
        requires_win: ticked(draft.requiresWin),
        over_several_bets: ticked(draft.overSeveral),
      };
    case "parlay_boost":
      return {
        ...(draft.grows ? { boost_by_legs: byLegs(draft) } : oneBoost(draft)),
        min_leg_odds: figure(draft.minLegOdds),
        max_stake: figure(draft.maxStake),
        max_extra: figure(draft.maxExtra),
        parlay_type: draft.parlayType,
        sgp_plus: ticked(takesSgpPlus(draft)),
      };
    case "parlay_insurance":
      return {
        legs: figure(draft.legs),
        min_leg_odds: figure(draft.minLegOdds),
        max_stake: figure(draft.maxStake),
        refund: figure(draft.refund),
        bonus_bet_value: figure(draft.bonusBetValue),
      };
    case "boosted_price": {
      const prop = draft.market === "prop";
      return {
        odds: figure(draft.odds),
        max_stake: figure(draft.maxStake),
        market: prop ? oneOrMore(list(draft.propMarket)) : draft.market,
        player: prop ? words(draft.player) : undefined,
        pick: words(draft.pick),
        point: figure(draft.point),
      };
    }
    case "early_win":
      return { margin: figure(draft.margin), max_stake: figure(draft.maxStake) };
    case "king_of_the_court":
      return {
        stake: figure(draft.stake),
        pool: figure(draft.pool),
        entrants: figure(draft.entrants),
        bonus_bet_value: figure(draft.bonusBetValue),
      };
  }
}

/** A parlay boost of one size: for that many legs, or that many or more. */
function oneBoost(draft: Draft): Record<string, unknown> {
  const legs = figure(draft.legs);
  return {
    boost: figure(draft.boost),
    legs: draft.orMore ? undefined : legs,
    min_legs: draft.orMore ? legs : undefined,
  };
}

/** A parlay boost that grows with the legs: the boost for each number of legs given. */
function byLegs(draft: Draft): Record<string, unknown> {
  const given: Record<string, unknown> = {};
  for (const count of LEG_COUNTS) {
    const boost = figure(draft.byLegs[count] ?? "");
    if (boost !== undefined) given[String(count)] = boost;
  }
  return given;
}

/** The promotion as the service takes it, with each value named as the file names it. */
function promotionBody(draft: Draft): Record<string, unknown> {
  return {
    name: words(draft.name),
    book: draft.book,
    kind: draft.kind,
    ...offer(draft),
    ...limits(draft),
    expires: moment(draft.expiresDay, draft.expiresTime),
    terms: words(draft.terms),
  };
}

type Sending =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; changed: PromoChanged }
  | { status: "error"; message: string };

/**
 * The form that adds a promotion to the promotions file, with the boxes its kind takes.
 * `onAdded` reloads the page once it is in, which reads no prices. `onLost` is called when its
 * answer was lost, so that it may be in all the same.
 */
export function AddPromotion({ onAdded, onLost }: { onAdded: () => void; onLost: () => void }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [sending, setSending] = useState<Sending>({ status: "idle" });

  function set<K extends keyof Draft>(name: K, value: Draft[K]) {
    setDraft((now) => ({ ...now, [name]: value }));
  }

  /**
   * A box for one value. It has no placeholder: an example in grey reads as a value already
   * there once the form clears, so examples go in the field's hint, which `hinted` ties to it.
   */
  function text(name: keyof Draft, id: string, extra: { type?: string; hinted?: boolean } = {}) {
    const value = draft[name];
    return (
      <input
        id={id}
        type={extra.type ?? "text"}
        aria-describedby={extra.hinted === true ? `${id}-hint` : undefined}
        autoComplete="off"
        value={typeof value === "string" ? value : ""}
        onChange={(event) => {
          set(name, event.target.value);
        }}
      />
    );
  }

  function check(name: keyof Draft, label: string) {
    return (
      <label className="check">
        <input
          type="checkbox"
          checked={draft[name] === true}
          onChange={(event) => {
            set(name, event.target.checked);
          }}
        />{" "}
        {label}
      </label>
    );
  }

  function choice(
    name: string,
    legend: string,
    options: [string, boolean][],
    pick: (first: boolean) => void,
  ) {
    return (
      <fieldset className="choice">
        <legend>{legend}</legend>
        {options.map(([label, checked], index) => (
          <label key={label}>
            <input
              type="radio"
              name={name}
              checked={checked}
              onChange={() => {
                pick(index === 0);
              }}
            />{" "}
            {label}
          </label>
        ))}
      </fieldset>
    );
  }

  function select(name: keyof Draft, id: string, options: [string, string][]) {
    const value = draft[name];
    return (
      <select
        id={id}
        value={typeof value === "string" ? value : ""}
        onChange={(event) => {
          set(name, event.target.value);
        }}
      >
        {options.map(([option, shown]) => (
          <option key={option} value={option}>
            {shown}
          </option>
        ))}
      </select>
    );
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<PromoChanged>(paths.promos, promotionBody(draft)).then(
      (changed) => {
        setSending({ status: "done", changed });
        // The next promotion starts empty but for its book and its kind.
        setDraft({ ...EMPTY, book: draft.book, kind: draft.kind, sport: defaultSport(draft.kind) });
        onAdded();
      },
      (error: unknown) => {
        setSending({ status: "error", message: failure(error) });
        if (wasLost(error)) onLost();
      },
    );
  }

  const kind = draft.kind;
  const futures = TAKE_FUTURES.has(kind) && draft.futures;
  // The box for prop markets says what an alternate market costs, for a kind that has one.
  const alternatesAlone = TAKE_ALTERNATES.has(kind) && !TAKE_PROPS.has(kind);
  const parlay = kind === "parlay_boost" || kind === "parlay_insurance";
  const oddsHint = parlay
    ? "The whole parlay's price, in American odds, such as +300."
    : "In American odds: -200 is -200 or longer.";
  const busy = sending.status === "sending";

  const stakeUpTo = (
    <Field id="promo-max-stake" label="Stake up to, in dollars">
      {text("maxStake", "promo-max-stake")}
    </Field>
  );
  const boost = (
    <Field id="promo-boost" label="Boost, in percent">
      {text("boost", "promo-boost")}
    </Field>
  );
  const extra = (
    <Field id="promo-max-extra" label="Extra winnings up to, in dollars" hint="If the promotion caps them.">
      {text("maxExtra", "promo-max-extra", { hinted: true })}
    </Field>
  );
  const refund = (
    <Field id="promo-refund" label="Refund, in percent" hint="All of it, if left empty.">
      {text("refund", "promo-refund", { hinted: true })}
    </Field>
  );
  const counted = (
    <Field
      id="promo-bonus-value"
      label="Bonus bets counted at, in percent"
      hint="Of their face value. The tool's own figure, if left empty."
    >
      {text("bonusBetValue", "promo-bonus-value", { hinted: true })}
    </Field>
  );
  const legOdds = (
    <Field id="promo-leg-odds" label="Shortest odds for a leg" hint="Such as -200.">
      {text("minLegOdds", "promo-leg-odds", { hinted: true })}
    </Field>
  );
  const parlayTypes = (
    <>
      <Field id="promo-parlay-type" label="Parlays it takes">
        {select("parlayType", "promo-parlay-type", PARLAY_TYPES)}
      </Field>
      {draft.parlayType !== "across_games" && check("sgpPlus", "It also takes SGP+ or SGPx")}
    </>
  );
  const sport = (
    <>
      <Field id="promo-sport" label="Sport">
        {select("sport", "promo-sport", [...SPORTS, [ANOTHER, "Another, or several"]])}
      </Field>
      {draft.sport === ANOTHER && (
        <Field
          id="promo-sports"
          label="Sport keys"
          hint="The odds provider's names, with commas between, such as mma_mixed_martial_arts, boxing_boxing."
        >
          {text("sports", "promo-sports", { hinted: true })}
        </Field>
      )}
    </>
  );

  return (
    <details className="bet-form">
      <summary>Add a promotion</summary>
      <form onSubmit={submit}>
        <Field id="promo-name" label="Name" hint="What the page calls it. Each promotion needs a name of its own.">
          {text("name", "promo-name", { hinted: true })}
        </Field>
        <Field id="promo-book" label="Book">
          <select
            id="promo-book"
            value={draft.book}
            onChange={(event) => {
              set("book", event.target.value === "draftkings" ? "draftkings" : "fanduel");
            }}
          >
            <option value="fanduel">FanDuel</option>
            <option value="draftkings">DraftKings</option>
          </select>
        </Field>
        <Field id="promo-kind" label="Kind">
          <select
            id="promo-kind"
            value={kind}
            onChange={(event) => {
              const picked = KINDS.find(([value]) => value === event.target.value);
              if (picked === undefined) return;
              const [chosen] = picked;
              setDraft((now) => withKind(now, chosen));
            }}
          >
            {KINDS.map(([value, shown]) => (
              <option key={value} value={value}>
                {shown}
              </option>
            ))}
          </select>
        </Field>
        {TAKE_FUTURES.has(kind) &&
          choice(
            "promo-on",
            "It is for",
            [
              ["A game", !draft.futures],
              ["A futures bet", draft.futures],
            ],
            (game) => {
              set("futures", !game);
            },
          )}

        {kind === "bonus_bet" && (
          <Field id="promo-amount" label="Amount, in dollars">
            {text("amount", "promo-amount")}
          </Field>
        )}
        {kind === "profit_boost" && (
          <>
            {boost}
            {stakeUpTo}
            {extra}
            {!futures && check("parlays", "It also takes a parlay")}
            {!futures && draft.parlays && parlayTypes}
          </>
        )}
        {kind === "no_sweat" && (
          <>
            {stakeUpTo}
            {refund}
            <Field id="promo-refund-as" label="Refund paid in">
              {select("refundAs", "promo-refund-as", [
                ["bonus_bet", "Bonus bets"],
                ["cash", "Cash"],
              ])}
            </Field>
            {draft.refundAs === "bonus_bet" && counted}
          </>
        )}
        {kind === "deposit_match" && (
          <>
            <Field id="promo-amount" label="Bonus, in dollars">
              {text("amount", "promo-amount")}
            </Field>
            {choice(
              "promo-wagering",
              "Wagering it needs",
              [
                ["Times the bonus", draft.byPlaythrough],
                ["In dollars", !draft.byPlaythrough],
              ],
              (playthrough) => {
                set("byPlaythrough", playthrough);
              },
            )}
            {draft.byPlaythrough ? (
              <Field id="promo-playthrough" label="Playthrough, times the bonus" hint="Such as 10.">
                {text("playthrough", "promo-playthrough", { hinted: true })}
              </Field>
            ) : (
              <Field id="promo-wagering" label="Wagering, in dollars">
                {text("wagering", "promo-wagering")}
              </Field>
            )}
          </>
        )}
        {kind === "bet_and_get" && (
          <>
            <Field
              id="promo-stake"
              label="Qualifying stake, in dollars"
              hint="Or the amount to wager, when it can be over more than one bet."
            >
              {text("stake", "promo-stake", { hinted: true })}
            </Field>
            {choice(
              "promo-earns",
              "It earns",
              [
                ["Bonus bets", draft.earnsBonus],
                ["Something else", !draft.earnsBonus],
              ],
              (bonus) => {
                set("earnsBonus", bonus);
              },
            )}
            {draft.earnsBonus ? (
              <>
                <Field id="promo-bonus" label="Bonus bets, in dollars">
                  {text("bonus", "promo-bonus")}
                </Field>
                {counted}
              </>
            ) : (
              <>
                <Field id="promo-reward" label="Reward" hint="What it is, such as a month of a streaming service.">
                  {text("reward", "promo-reward", { hinted: true })}
                </Field>
                <Field
                  id="promo-reward-value"
                  label="Its worth to you, in dollars"
                  hint="Which can be less than its price."
                >
                  {text("rewardValue", "promo-reward-value", { hinted: true })}
                </Field>
              </>
            )}
            {check("requiresWin", "Paid only if the bet wins")}
            {check("overSeveral", "Wagered over more than one bet")}
          </>
        )}
        {kind === "parlay_boost" && (
          <>
            {choice(
              "promo-grows",
              "The boost",
              [
                ["One boost", !draft.grows],
                ["Grows with the legs", draft.grows],
              ],
              (one) => {
                set("grows", !one);
              },
            )}
            {draft.grows ? (
              <fieldset className="legs">
                <legend>Boost for each number of legs, in percent</legend>
                <span className="soft">The most legs given counts for any parlay longer.</span>
                {LEG_COUNTS.map((count) => (
                  <div className="field" key={count}>
                    <label htmlFor={`promo-legs-${String(count)}`}>{count} legs</label>
                    <input
                      id={`promo-legs-${String(count)}`}
                      type="text"
                      autoComplete="off"
                      value={draft.byLegs[count] ?? ""}
                      onChange={(event) => {
                        const typed = event.target.value;
                        setDraft((now) => ({ ...now, byLegs: { ...now.byLegs, [count]: typed } }));
                      }}
                    />
                  </div>
                ))}
              </fieldset>
            ) : (
              <>
                {boost}
                <Field id="promo-legs" label="Legs">
                  {text("legs", "promo-legs")}
                </Field>
                {check("orMore", "Or more legs")}
              </>
            )}
            {legOdds}
            {stakeUpTo}
            {extra}
            {parlayTypes}
          </>
        )}
        {kind === "parlay_insurance" && (
          <>
            <Field id="promo-legs" label="Legs">
              {text("legs", "promo-legs")}
            </Field>
            {legOdds}
            {stakeUpTo}
            {refund}
            {counted}
          </>
        )}
        {kind === "early_win" && (
          <>
            <Field
              id="promo-margin"
              label="Lead it needs, in points"
              hint="The lead that pays it as a win, such as 10 for 10 up to win."
            >
              {text("margin", "promo-margin", { hinted: true })}
            </Field>
            {stakeUpTo}
          </>
        )}
        {kind === "king_of_the_court" && (
          <>
            <Field
              id="promo-stake"
              label="Qualifying stake, in dollars"
              hint="The smallest bet that qualifies, such as 5."
            >
              {text("stake", "promo-stake", { hinted: true })}
            </Field>
            <Field id="promo-pool" label="Bonus bets shared out, in dollars" hint="The whole pool, such as 1000000.">
              {text("pool", "promo-pool", { hinted: true })}
            </Field>
            <Field
              id="promo-entrants"
              label="People who enter"
              hint="Your own guess. The tool's estimate, if left empty."
            >
              {text("entrants", "promo-entrants", { hinted: true })}
            </Field>
            {counted}
            <Field
              id="promo-night"
              label="Day of the games"
              hint="Each of that day's games costs a credit when prices are read."
            >
              {text("gameDay", "promo-night", { type: "date", hinted: true })}
            </Field>
          </>
        )}
        {kind === "boosted_price" && (
          <>
            <Field id="promo-odds" label="Boosted odds" hint="As the promotion shows them, such as +130.">
              {text("odds", "promo-odds", { hinted: true })}
            </Field>
            {stakeUpTo}
            <Field id="promo-market" label="Market">
              {select("market", "promo-market", BOOSTED_MARKETS)}
            </Field>
            {draft.market === "prop" && (
              <>
                <Field
                  id="promo-prop-market"
                  label="Prop market"
                  hint="The odds provider's key, such as player_points, or two with a comma between."
                >
                  {text("propMarket", "promo-prop-market", { hinted: true })}
                </Field>
                <Field id="promo-player" label="Player" hint="Their name, or part of it.">
                  {text("player", "promo-player", { hinted: true })}
                </Field>
              </>
            )}
            <Field id="promo-pick" label="Pick" hint="A team, or Over, Under, Yes or No.">
              {text("pick", "promo-pick", { hinted: true })}
            </Field>
            <Field id="promo-point" label="Line" hint="Such as 29.5 for 30 or more. Empty for a moneyline.">
              {text("point", "promo-point", { hinted: true })}
            </Field>
            <Field id="promo-team" label="Team" hint="Part of a team's name in the game.">
              {text("games", "promo-team", { hinted: true })}
            </Field>
            <Field id="promo-game-day" label="Day of the game">
              {text("gameDay", "promo-game-day", { type: "date" })}
            </Field>
            {sport}
          </>
        )}

        {!OWN_GAMES.has(kind) &&
          (futures ? (
            <>
              <Field
                id="promo-competition"
                label="Competition"
                hint="The odds provider's key for it, which sportstools futures lists, such as americanfootball_nfl_super_bowl_winner."
              >
                {text("competition", "promo-competition", { hinted: true })}
              </Field>
              <Field
                id="promo-outcomes"
                label="Outcomes"
                hint="Parts of the names it may be used on, with commas between, when it is not any."
              >
                {text("games", "promo-outcomes", { hinted: true })}
              </Field>
            </>
          ) : (
            <>
              {sport}
              {kind !== "early_win" && (
                <fieldset className="choice" aria-describedby={alternatesAlone ? "promo-markets-hint" : undefined}>
                  <legend>Markets</legend>
                  {marketChoices(kind).map(([market, shown]) => (
                    <label key={market}>
                      <input
                        type="checkbox"
                        checked={draft.markets.includes(market)}
                        onChange={(event) => {
                          const on = event.target.checked;
                          setDraft((now) => ({
                            ...now,
                            markets: on
                              ? [...now.markets, market]
                              : now.markets.filter((each) => each !== market),
                          }));
                        }}
                      />{" "}
                      {shown}
                    </label>
                  ))}
                </fieldset>
              )}
              {alternatesAlone && (
                <p className="soft" id="promo-markets-hint">
                  Each alternate market ticked costs a credit for each game read.
                </p>
              )}
              {TAKE_PROPS.has(kind) && (
                <Field
                  id="promo-props"
                  label="Prop markets"
                  hint="The odds provider's keys, with commas between, such as player_pass_yds. Each, like each alternate market ticked, costs a credit for each game read."
                >
                  {text("props", "promo-props", { hinted: true })}
                </Field>
              )}
              <Field
                id="promo-teams"
                label="Teams"
                hint="Parts of team names, with commas between, when it is only for certain games."
              >
                {text("games", "promo-teams", { hinted: true })}
              </Field>
              <Field id="promo-from-day" label="First day of games" hint="When it is only for games from a day.">
                {text("fromDay", "promo-from-day", { type: "date", hinted: true })}
              </Field>
              <Field id="promo-from-time" label="First kickoff time">
                {text("fromTime", "promo-from-time", { type: "time" })}
              </Field>
              <Field id="promo-to-day" label="Last day of games" hint="When it is only for games up to a day.">
                {text("toDay", "promo-to-day", { type: "date", hinted: true })}
              </Field>
              <Field id="promo-to-time" label="Last kickoff time">
                {text("toTime", "promo-to-time", { type: "time" })}
              </Field>
            </>
          ))}
        {kind !== "boosted_price" && (
          <>
            <Field id="promo-min-odds" label="Shortest odds" hint={oddsHint}>
              {text("minOdds", "promo-min-odds", { hinted: true })}
            </Field>
            <Field id="promo-max-odds" label="Longest odds">
              {text("maxOdds", "promo-max-odds")}
            </Field>
          </>
        )}
        <Field id="promo-expires" label="Day it expires" hint="The last day it can be used, if it has one.">
          {text("expiresDay", "promo-expires", { type: "date", hinted: true })}
        </Field>
        <Field id="promo-expires-time" label="Time it expires" hint="The end of the day, if left empty.">
          {text("expiresTime", "promo-expires-time", { type: "time", hinted: true })}
        </Field>
        <Field id="promo-terms" label="Terms" hint="Its own terms, in your words. They are shown with its best use.">
          {text("terms", "promo-terms", { hinted: true })}
        </Field>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Adding…" : "Add this promotion"}
        </button>
        {sending.status === "error" && (
          <p className="error" role="alert">
            <Prose text={sending.message} />
          </p>
        )}
        {sending.status === "done" && (
          <div role="status">
            <Outline items={sending.changed.lines} />
          </div>
        )}
      </form>
    </details>
  );
}

/**
 * A button under a promotion that takes it out of the promotions file, as when it has been
 * used. It asks first, since a promotion taken out is typed in again to get it back.
 * `onRemoved` gets what the service said.
 */
export function RemovePromotion({
  name,
  onRemoved,
}: {
  name: string;
  onRemoved: (changed: PromoChanged) => void;
}) {
  const [asking, setAsking] = useState(false);
  const [sending, setSending] = useState<Sending>({ status: "idle" });

  function remove() {
    setSending({ status: "sending" });
    post<PromoChanged>(paths.promoRemove, { name }).then(onRemoved, (error: unknown) => {
      setSending({ status: "error", message: failure(error) });
    });
  }

  const busy = sending.status === "sending";
  return (
    <div className="remove">
      {asking ? (
        <>
          <span>Take {name} out of the promotions file?</span>{" "}
          <button type="button" onClick={remove} disabled={busy} aria-busy={busy}>
            {busy ? "Removing…" : "Remove it"}
          </button>{" "}
          <button
            type="button"
            onClick={() => {
              setAsking(false);
              setSending({ status: "idle" });
            }}
            disabled={busy}
          >
            Keep it
          </button>
        </>
      ) : (
        <button
          type="button"
          onClick={() => {
            setAsking(true);
          }}
        >
          Remove {name}
        </button>
      )}
      {sending.status === "error" && (
        <p className="error" role="alert">
          <Prose text={sending.message} />
        </p>
      )}
    </div>
  );
}
