import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Prose } from "./components";
import { failure, Field, figure, SPORTS, wasLost, words } from "./forms";
import type { BetChanged, Match } from "./types";

// The forms under an open bet on the Bets page that get it ready for a closing price. One
// matches it to its game: the bet itself, as `bets link` does for a bet logged in your own
// words, or a parlay's next leg, as `bets leg` does, which also says which games the parlay
// counts on. The game is looked up at the odds provider, which costs no credits. The other
// names the player of a prop matched to its game without one, as `bets player` does. The
// service says what the bet still needs, and these forms ask for no more: they only gather
// what was typed, and the service checks it and says, in the command line's words, what was
// matched or why it was not. Where the command line would name one of its options, a refusal
// names one of this form's boxes by its label, from LINK_FORM and LEG_FORM in
// src/sportstools/api/reports.py. A label renamed here is renamed there too:
// tests/api/test_bet_matching.py fails until it is.

type Sending =
  | { status: "idle" }
  | { status: "sending" }
  /** `lostLeg` is the parlay's leg it was for, when its answer was lost: it may be matched. */
  | { status: "error"; message: string; lostLeg: number | null };

const LEG_MARKETS: [string, string][] = [
  ["h2h", "Moneyline"],
  ["spreads", "Spread"],
  ["totals", "Total"],
  ["alternate_spreads", "Alternate spread"],
  ["alternate_totals", "Alternate total"],
  ["prop", "Player prop"],
];

/** The leg markets with a line: a player's over or under has one too. */
const WITH_A_LINE = new Set(["spreads", "totals", "alternate_spreads", "alternate_totals", "prop"]);

interface Draft {
  game: string;
  day: string;
  pick: string;
  player: string;
  point: string;
  market: string;
  /** A player prop's market, by the odds provider's name for it. */
  other: string;
  /** The leg's sport, by the odds provider's name for it. Empty until one is picked. */
  sport: string;
  legs: string;
}

const EMPTY: Draft = {
  game: "",
  day: "",
  pick: "",
  player: "",
  point: "",
  market: "h2h",
  other: "",
  sport: "",
  legs: "",
};

/** The boxes for a parlay's next leg: empty, in the same market and sport as the last. */
function nextLeg(last: Draft): Draft {
  return { ...EMPTY, market: last.market, sport: last.sport };
}

/** The match as the service takes it, with each field named as the command's option is. */
function matchBody(match: Match, draft: Draft): Record<string, unknown> {
  const shared = { game: words(draft.game), kickoff: words(draft.day), pick: words(draft.pick) };
  if (match.kind === "bet") {
    return {
      ...shared,
      player: match.player ? words(draft.player) : undefined,
      point: match.line ? figure(draft.point) : undefined,
    };
  }
  const prop = draft.market === "prop";
  return {
    ...shared,
    market: prop ? words(draft.other) : draft.market,
    player: prop ? words(draft.player) : undefined,
    point: WITH_A_LINE.has(draft.market) ? figure(draft.point) : undefined,
    // Left out, the leg is in the parlay's sport.
    sport: draft.sport === match.sport ? undefined : words(draft.sport),
    legs: match.legs === null ? figure(draft.legs) : undefined,
  };
}

/** The sports a leg can be in: those listed, and the parlay's own if it is not among them. */
function legSports(match: Match): [string, string][] {
  const own = match.sport;
  if (own === null || SPORTS.some(([value]) => value === own)) return SPORTS;
  return [[own, own], ...SPORTS];
}

/** What the form is for, as its heading says it: the bet, or which leg of the parlay. */
function title(match: Match): string {
  if (match.kind === "bet") return "Match to its game";
  const of = match.legs === null ? "" : ` of ${String(match.legs)}`;
  return `Match leg ${String(match.leg ?? 1)}${of}`;
}

/**
 * The form under an open bet that matches it, or a parlay's next leg, to its game, as
 * `sportstools bets link` and `bets leg` do. `match` is what the service says it still needs.
 * `onMatched` gets what the service said, and `onLost` is called when its answer was lost.
 */
export function MatchBet({
  betId,
  match,
  onMatched,
  onLost,
}: {
  betId: number;
  match: Match;
  onMatched: (changed: BetChanged) => void;
  onLost: () => void;
}) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `match-${String(betId)}`;
  const leg = match.kind === "leg";
  const number = match.leg ?? 1;

  // The leg whose answer was lost is matched once the page asks for a later one. Its boxes and
  // its message are then out of date, and the form starts on the next leg, as after an answer.
  if (sending.status === "error" && sending.lostLeg !== null && sending.lostLeg < number) {
    setSending({ status: "idle" });
    setDraft(nextLeg(draft));
  }

  /** A box for one field, tied to its hint when it has one. */
  function text(name: keyof Draft, extra: { type?: string; hinted?: boolean } = {}) {
    const box = `${id}-${name}`;
    return (
      <input
        id={box}
        type={extra.type ?? "text"}
        aria-describedby={extra.hinted === true ? `${box}-hint` : undefined}
        autoComplete="off"
        value={draft[name]}
        onChange={(event) => {
          setDraft((now) => ({ ...now, [name]: event.target.value }));
        }}
      />
    );
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    const path = leg ? paths.leg(betId) : paths.link(betId);
    post<BetChanged>(path, matchBody(match, draft)).then(
      (changed) => {
        setSending({ status: "idle" });
        setDraft(nextLeg(draft));
        onMatched(changed);
      },
      (error: unknown) => {
        const lost = wasLost(error);
        setSending({ status: "error", message: failure(error), lostLeg: leg && lost ? number : null });
        if (lost) onLost();
      },
    );
  }

  const busy = sending.status === "sending";
  const prop = leg && draft.market === "prop";
  return (
    <details className="bet-form match">
      <summary>{title(match)}</summary>
      <form onSubmit={submit}>
        {leg && (
          <Field id={`${id}-sport`} label="Sport">
            <select
              id={`${id}-sport`}
              value={draft.sport === "" ? (match.sport ?? undefined) : draft.sport}
              onChange={(event) => {
                setDraft((now) => ({ ...now, sport: event.target.value }));
              }}
            >
              {legSports(match).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field id={`${id}-game`} label="Team" hint="Part of a team's name in the game, such as chiefs.">
          {text("game", { hinted: true })}
        </Field>
        <Field
          id={`${id}-day`}
          label="Day of the game"
          hint={leg ? "For a parlay placed a while ago." : "For a bet placed a while ago."}
        >
          {text("day", { type: "date", hinted: true })}
        </Field>
        {leg && (
          <Field id={`${id}-market`} label="Market">
            <select
              id={`${id}-market`}
              value={draft.market}
              onChange={(event) => {
                setDraft((now) => ({ ...now, market: event.target.value }));
              }}
            >
              {LEG_MARKETS.map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
        )}
        {prop && (
          <Field
            id={`${id}-other`}
            label="Market name"
            hint="The odds provider's, such as player_pass_yds."
          >
            {text("other", { hinted: true })}
          </Field>
        )}
        {(prop || (!leg && match.player)) && (
          <Field id={`${id}-player`} label="Player" hint="The full name.">
            {text("player", { hinted: true })}
          </Field>
        )}
        <Field
          id={`${id}-pick`}
          label="Pick"
          hint={leg ? "A team, over or under." : "Leave it empty to keep the bet's pick."}
        >
          {text("pick", { hinted: true })}
        </Field>
        {(leg ? WITH_A_LINE.has(draft.market) : match.line) && (
          <Field id={`${id}-point`} label="Line" hint="Such as -6.5 or 44.5.">
            {text("point", { hinted: true })}
          </Field>
        )}
        {leg && match.legs === null && (
          <Field id={`${id}-legs`} label="Legs" hint="How many legs the parlay has.">
            {text("legs", { hinted: true })}
          </Field>
        )}
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Matching…" : leg ? `Match leg ${String(number)}` : `Match bet ${String(betId)}`}
        </button>
        {sending.status === "error" && (
          <p className="error" role="alert">
            <Prose text={sending.message} />
          </p>
        )}
      </form>
    </details>
  );
}

/**
 * The form under a prop matched to its game without its player, which names the player, as
 * `sportstools bets player` does. `onNamed` gets what the service said, and `onLost` is called
 * when its answer was lost.
 */
export function NamePlayer({
  betId,
  onNamed,
  onLost,
}: {
  betId: number;
  onNamed: (changed: BetChanged) => void;
  onLost: () => void;
}) {
  const [player, setPlayer] = useState("");
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `player-${String(betId)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<BetChanged>(paths.player(betId), { player: words(player) }).then(
      (changed) => {
        setSending({ status: "idle" });
        onNamed(changed);
      },
      (error: unknown) => {
        setSending({ status: "error", message: failure(error), lostLeg: null });
        if (wasLost(error)) onLost();
      },
    );
  }

  const busy = sending.status === "sending";
  return (
    <details className="bet-form match">
      <summary>Name its player</summary>
      <form onSubmit={submit}>
        <Field id={id} label="Player" hint="The full name, such as Patrick Mahomes.">
          <input
            id={id}
            type="text"
            aria-describedby={`${id}-hint`}
            autoComplete="off"
            value={player}
            onChange={(event) => {
              setPlayer(event.target.value);
            }}
          />
        </Field>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Naming…" : `Name the player of bet ${String(betId)}`}
        </button>
        {sending.status === "error" && (
          <p className="error" role="alert">
            <Prose text={sending.message} />
          </p>
        )}
      </form>
    </details>
  );
}
