import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Prose } from "./components";
import { failure, Field, figure, moment, wasLost, words } from "./forms";
import type { BetChanged, BetDetails } from "./types";

// The form under every bet on the Bets page, open or settled, that corrects its details, as
// `sportstools bets edit` does. It starts from the bet as the log has it and only gathers
// what was typed: it sends the boxes changed and no others, and the service checks them and
// says, in the command line's words, what was corrected or why it was not. It sends the
// version of the bet the page showed, so the service refuses a bet that changed since, and
// the page is then read again to show it as it is now. A refusal names one of this form's
// boxes by its label, the same as the Add a bet form's in BetForms.tsx, from
// src/sportstools/api/reports.py. A label renamed here is renamed in both.

type Sending = { status: "idle" } | { status: "sending" } | { status: "error"; message: string };

/** What the form has a box for: the bet's details, less what the service says of them. */
type Boxes = Omit<BetDetails, "takes_player" | "takes_line" | "closing">;

/** The boxes that text is typed in. */
type TextBox = Exclude<keyof Boxes, "book" | "bonus_bet">;

/**
 * What the boxes change about the bet, with each field named as `bets edit`'s option is. A
 * box that still has what the bet has is left out. That matters most for when it was placed,
 * which the log keeps to the second and the boxes to the minute. A box emptied goes as null,
 * which clears it, and the service says so when a bet needs it.
 */
function corrections(details: BetDetails, boxes: Boxes): Record<string, unknown> {
  const same = (name: TextBox) => boxes[name].trim() === details[name].trim();
  const typed = (name: TextBox, read: (text: string) => number | string | undefined) =>
    same(name) ? undefined : (read(boxes[name]) ?? null);
  return {
    book: boxes.book === details.book ? undefined : boxes.book,
    pick: typed("pick", words),
    player: details.takes_player ? typed("player", words) : undefined,
    point: details.takes_line ? typed("point", figure) : undefined,
    odds: typed("odds", figure),
    stake: typed("stake", figure),
    boost: typed("boost", figure),
    boost_cap: typed("boost_cap", figure),
    bonus_bet: boxes.bonus_bet === details.bonus_bet ? undefined : boxes.bonus_bet,
    placed:
      same("placed_day") && same("placed_time")
        ? undefined
        : (moment(boxes.placed_day, boxes.placed_time) ?? null),
    note: same("note") ? undefined : boxes.note.trim(),
  };
}

/**
 * The button under a bet that opens the form to correct it. `version` and `details` are the
 * bet's as the page shows it. A settled bet's correction always sends its reason, which the
 * service asks for, and an open bet's sends one when it is typed.
 *
 * `onCorrected` gets what the service said. `onRefused` gets what it said when it would not
 * correct the bet, so the page can be read again and say so should the bet have gone from the
 * log, and whether its answer was lost, so that the bet may be corrected all the same. What was
 * typed stays then, and a box not touched shows the bet as it now is.
 */
export function CorrectBet({
  betId,
  version,
  details,
  settled,
  onCorrected,
  onRefused,
}: {
  betId: number;
  version: string;
  details: BetDetails;
  settled: boolean;
  onCorrected: (changed: BetChanged) => void;
  onRefused: (message: string, lost: boolean) => void;
}) {
  const [correcting, setCorrecting] = useState(false);
  // Only the boxes changed, so the others follow the bet when the page is read again.
  const [draft, setDraft] = useState<Map<keyof Boxes, string | boolean>>(new Map());
  const [reason, setReason] = useState("");
  // The bet's details as the page showed them when it was corrected here. Nothing more is
  // offered until the page has read it again, even when reading the log again fails. A read
  // gives the details afresh, so a bet nothing was changed about, whose version stays the
  // same, is offered again once the page has read it.
  const [doneFor, setDoneFor] = useState<BetDetails | null>(null);
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `correct-${String(betId)}`;
  const boxes: Boxes = { ...details, ...Object.fromEntries(draft) };

  if (doneFor === details) return null;

  /** Keep what a box has now. One put back to what the bet has counts as not touched. */
  function set<K extends keyof Boxes>(name: K, value: Boxes[K]) {
    setDraft((now) => {
      const next = new Map(now);
      if (value === details[name]) next.delete(name);
      else next.set(name, value);
      return next;
    });
  }

  /** Close the form and forget what was typed in it. */
  function close() {
    setCorrecting(false);
    setDraft(new Map());
    setReason("");
    setSending({ status: "idle" });
  }

  /** A box for one field, tied to its hint when it has one. */
  function text(name: TextBox, extra: { type?: string; hinted?: boolean } = {}) {
    const box = `${id}-${name}`;
    return (
      <input
        id={box}
        type={extra.type ?? "text"}
        aria-describedby={extra.hinted === true ? `${box}-hint` : undefined}
        autoComplete="off"
        value={boxes[name]}
        onChange={(event) => {
          set(name, event.target.value);
        }}
      />
    );
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    const body = {
      version,
      ...corrections(details, boxes),
      reason: settled ? reason.trim() : words(reason),
    };
    post<BetChanged>(paths.edit(betId), body).then(
      (changed) => {
        setDoneFor(details);
        close();
        onCorrected(changed);
      },
      (error: unknown) => {
        const message = failure(error);
        setSending({ status: "error", message });
        onRefused(message, wasLost(error));
      },
    );
  }

  if (!correcting) {
    return (
      <div className="correct">
        <button
          type="button"
          onClick={() => {
            setCorrecting(true);
          }}
        >
          Correct bet {betId}
        </button>
      </div>
    );
  }
  const busy = sending.status === "sending";
  return (
    <form className="bet-form correct" onSubmit={submit}>
      <p>Correct bet {betId}</p>
      <Field id={`${id}-book`} label="Book">
        <select
          id={`${id}-book`}
          value={boxes.book}
          onChange={(event) => {
            set("book", event.target.value === "draftkings" ? "draftkings" : "fanduel");
          }}
        >
          <option value="fanduel">FanDuel</option>
          <option value="draftkings">DraftKings</option>
        </select>
      </Field>
      {details.takes_player && (
        <Field id={`${id}-player`} label="Player" hint="The full name, for a prop.">
          {text("player", { hinted: true })}
        </Field>
      )}
      <Field id={`${id}-pick`} label="Pick" hint="A team, over or under.">
        {text("pick", { hinted: true })}
      </Field>
      {details.takes_line && (
        <Field id={`${id}-point`} label="Line" hint="Such as -6.5 or 44.5.">
          {text("point", { hinted: true })}
        </Field>
      )}
      <Field
        id={`${id}-odds`}
        label="Odds"
        hint="As the book listed them, before any boost, such as -110 or +150."
      >
        {text("odds", { hinted: true })}
      </Field>
      <Field id={`${id}-stake`} label="Stake" hint="In dollars.">
        {text("stake", { hinted: true })}
      </Field>
      <label className="check">
        <input
          type="checkbox"
          checked={boxes.bonus_bet}
          onChange={(event) => {
            set("bonus_bet", event.target.checked);
          }}
        />{" "}
        The stake was a bonus bet
      </label>
      <Field id={`${id}-boost`} label="Profit boost, in percent">
        {text("boost")}
      </Field>
      <Field id={`${id}-boost_cap`} label="Boost cap, in dollars">
        {text("boost_cap")}
      </Field>
      <Field id={`${id}-placed_day`} label="Day placed">
        {text("placed_day", { type: "date" })}
      </Field>
      <Field
        id={`${id}-placed_time`}
        label="Time placed"
        hint="The start of the day, if left empty."
      >
        {text("placed_time", { type: "time", hinted: true })}
      </Field>
      <Field id={`${id}-note`} label="Note">
        {/* Not an input, which would run the lines of a longer note together. */}
        <textarea
          id={`${id}-note`}
          rows={2}
          autoComplete="off"
          value={boxes.note}
          onChange={(event) => {
            set("note", event.target.value);
          }}
        />
      </Field>
      <Field
        id={`${id}-reason`}
        label="Reason"
        hint={
          settled
            ? "Such as typed it wrong."
            : "Only if you want one kept, such as typed it wrong."
        }
      >
        <input
          id={`${id}-reason`}
          type="text"
          aria-describedby={`${id}-reason-hint`}
          autoComplete="off"
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
          }}
        />
      </Field>
      {details.closing !== null && (
        <p>
          <Prose text={details.closing} />
        </p>
      )}
      <p>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Correcting…" : "Correct it"}
        </button>{" "}
        <button type="button" disabled={busy} onClick={close}>
          Keep it
        </button>
      </p>
      {sending.status === "error" && (
        <p className="error" role="alert">
          <Prose text={sending.message} />
        </p>
      )}
    </form>
  );
}
