import { useCallback, useEffect, useState } from "react";

import { address, ANSWER_LOST, ApiError, get, post } from "./api";
import type { Params } from "./api";
import type { KeptLeagues, ReviewLink } from "./types";

export type Report<T> =
  | { status: "loading" }
  /** `review` is where to look back instead, when the week asked for is over, and `kept` the
   * dynasty leagues whose values and trades go on once a season is. */
  | { status: "error"; message: string; review: ReviewLink | null; kept: KeptLeagues | null }
  | { status: "ready"; data: T };

interface Held<T> {
  path: string;
  report: Report<T>;
  /**
   * How new the report is, as Date.now gives it: when it was asked for, or when it came if the
   * service had something to do first. Null for one that failed.
   */
  at: number | null;
}

interface Failed {
  path: string;
  message: string;
}

/** When a form's answer was last lost on a page. */
interface Lost {
  path: string;
  at: number;
}

const NONE: Params = {};

/** How often a page is read again once a form's answer was lost on it. */
const LOST_SECONDS = 5;

/**
 * How long after the loss the page goes on being read: the minute the app says to wait before
 * you look. The service may still be at work on the form when its answer is lost, as when a
 * bet's game is looked up, so an earlier read can miss what it then saves.
 */
export const LOST_MS = 60_000;

function failure(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/** A report that failed, with where else to go that the service may have given. */
function errorReport<T>(error: unknown): Report<T> {
  const { review, kept } = error instanceof ApiError ? error : { review: null, kept: null };
  return { status: "error", message: failure(error), review, kept };
}

/**
 * A report from the service, loaded when the path or its params change.
 *
 * `reload` reads it again, asking the service to go back to Sleeper, and `reloading` is
 * true while it does. The report on screen stays until the new one arrives. `again` reads
 * it again as it was first read, and keeps the report on screen if that fails.
 *
 * `act` sends a POST, which is the only way the app spends credits or starts a long run,
 * so nothing here calls it: a page does, when a button is pressed. Its answer takes the
 * report's place. When it fails the report stays, and `actionError` says why.
 *
 * `look` is `again` for a page that follows something as it happens: it is over once the answer
 * is in. `missed` says why the last read of a report on screen failed, until one goes through.
 * With `keep`, a `reload` that fails leaves the report on screen too, and `missed` says why.
 *
 * When the answer to a form on the page is lost, the report is read again every few seconds,
 * until one asked for a minute or more after the loss is in, so that a look at the page tells
 * whether the form went through. `readAt` is how new the report on screen is: when it was asked
 * for, or when it came after a `reload` or an `act`. It is null without one. `acted` is how many
 * times `act` has gone through, or may have, its answer being lost.
 */
export function useReport<T>(
  path: string,
  params: Params = NONE,
  keep = false,
): {
  report: Report<T>;
  reloading: boolean;
  reload: () => void;
  again: () => void;
  look: () => Promise<void>;
  missed: string | null;
  acting: boolean;
  actionError: string | null;
  act: (to: string) => void;
  acted: number;
  readAt: number | null;
} {
  const key = address(path, params);
  const [held, setHeld] = useState<Held<T> | null>(null);
  const [reloading, setReloading] = useState(false);
  const [acting, setActing] = useState(false);
  const [acted, setActed] = useState(0);
  const [failed, setFailed] = useState<Failed | null>(null);
  const [miss, setMiss] = useState<Failed | null>(null);
  const [lost, setLost] = useState<Lost | null>(null);

  const show = useCallback(
    (report: Report<T>, at: number | null) => {
      setHeld((now) => {
        // An answer for another path is the last page's, and is dropped.
        if (now?.path !== key) return now;
        // So is one older than the report on screen, such as a read that began before a bet was
        // logged and ended after the log was read again.
        if (at !== null && now.at !== null && at < now.at) return now;
        return { path: key, report, at };
      });
    },
    [key],
  );

  useEffect(() => {
    let current = true;
    const at = Date.now();
    get<T>(key).then(
      (data) => {
        if (current) setHeld({ path: key, report: { status: "ready", data }, at });
      },
      (error: unknown) => {
        if (current) setHeld({ path: key, report: errorReport(error), at: null });
      },
    );
    return () => {
      current = false;
    };
  }, [key]);

  const reload = useCallback(() => {
    setReloading(true);
    get<T>(key, { refresh: true })
      .then(
        (data) => {
          show({ status: "ready", data }, Date.now());
          setMiss(null);
        },
        (error: unknown) => {
          if (keep) setMiss({ path: key, message: failure(error) });
          else show(errorReport(error), null);
        },
      )
      .finally(() => {
        setReloading(false);
      });
  }, [key, show, keep]);

  const look = useCallback(() => {
    const at = Date.now();
    return get<T>(key).then(
      (data) => {
        show({ status: "ready", data }, at);
        setMiss(null);
      },
      (error: unknown) => {
        // The report on screen is still the newest there is.
        setMiss({ path: key, message: failure(error) });
      },
    );
  }, [key, show]);

  const again = useCallback(() => {
    void look();
  }, [look]);

  const act = useCallback(
    (to: string) => {
      setActing(true);
      setFailed(null);
      post<T>(to)
        .then(
          (data) => {
            show({ status: "ready", data }, Date.now());
            setMiss(null);
            setActed((now) => now + 1);
          },
          (error: unknown) => {
            setFailed({ path: key, message: failure(error) });
            if (error instanceof ApiError && error.lostAt !== null) setActed((now) => now + 1);
          },
        )
        .finally(() => {
          setActing(false);
        });
    },
    [key, show],
  );

  useEffect(() => {
    const heard = (event: Event) => {
      if (event instanceof CustomEvent && typeof event.detail === "number") {
        setLost({ path: key, at: event.detail });
      }
    };
    window.addEventListener(ANSWER_LOST, heard);
    return () => {
      window.removeEventListener(ANSWER_LOST, heard);
    };
  }, [key]);

  const readAgain = useCallback(() => {
    const at = Date.now();
    return get<T>(key).then(
      (data) => {
        show({ status: "ready", data }, at);
        setMiss(null);
      },
      () => {
        // The form has said what to check. The next read is a few seconds away.
      },
    );
  }, [key, show]);
  const readAt = held?.path === key ? held.at : null;
  // A page that shows an error has no form on it, and nothing to look at.
  const inDoubt = lost?.path === key && readAt !== null && readAt < lost.at + LOST_MS;
  useFollow(inDoubt ? LOST_SECONDS : null, readAgain);

  // A report for another path is the last page's: this one is still loading.
  const report: Report<T> = held?.path === key ? held.report : { status: "loading" };
  const actionError = failed?.path === key ? failed.message : null;
  const missed = miss?.path === key ? miss.message : null;
  return {
    report,
    reloading,
    reload,
    again,
    look,
    missed,
    acting,
    actionError,
    act,
    acted,
    readAt,
  };
}

/**
 * Reads something again every `seconds` while the page is on screen, and at once when the page
 * comes back to it, as when a phone is unlocked. Each wait starts once the last read is over, so
 * a slow one is never asked for twice. Null stops it.
 */
export function useFollow(seconds: number | null, read: () => Promise<void>): void {
  useEffect(() => {
    if (seconds === null) return undefined;
    let timer: number | undefined;
    let reading = false;
    let stopped = false;
    const wait = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(look, seconds * 1000);
    };
    const look = () => {
      // Out of sight nothing is read: coming back to the page reads at once.
      if (stopped || reading || document.hidden) return;
      reading = true;
      window.clearTimeout(timer);
      void read().finally(() => {
        reading = false;
        if (!stopped) wait();
      });
    };
    wait();
    document.addEventListener("visibilitychange", look);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [seconds, read]);
}
