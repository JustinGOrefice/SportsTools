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
}

interface Failed {
  path: string;
  message: string;
}

/** A form's answer lost on a page, and whether the page has been read again since. */
interface Lost {
  path: string;
  reread: boolean;
}

const NONE: Params = {};

/**
 * How long after a form's answer was lost the page is read again, and how often until a read
 * goes through. The service may still be at work on the form when its answer is lost, as when a
 * bet's game is looked up, so a read at once could miss what it then saves.
 */
const LOST_SECONDS = 5;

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
 * When the answer to a form on the page is lost, the report is read again until a read goes
 * through, so that a look at the page tells whether the form did. `reread` is whether one has
 * since, and null when no answer was lost.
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
  reread: boolean | null;
} {
  const key = address(path, params);
  const [held, setHeld] = useState<Held<T> | null>(null);
  const [reloading, setReloading] = useState(false);
  const [acting, setActing] = useState(false);
  const [failed, setFailed] = useState<Failed | null>(null);
  const [miss, setMiss] = useState<Failed | null>(null);
  const [lost, setLost] = useState<Lost | null>(null);

  const show = useCallback(
    (report: Report<T>) => {
      // An answer for another path is the last page's, and is dropped.
      setHeld((now) => (now?.path === key ? { path: key, report } : now));
    },
    [key],
  );

  useEffect(() => {
    let current = true;
    get<T>(key).then(
      (data) => {
        if (current) setHeld({ path: key, report: { status: "ready", data } });
      },
      (error: unknown) => {
        if (current) setHeld({ path: key, report: errorReport(error) });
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
          show({ status: "ready", data });
          setMiss(null);
        },
        (error: unknown) => {
          if (keep) setMiss({ path: key, message: failure(error) });
          else show(errorReport(error));
        },
      )
      .finally(() => {
        setReloading(false);
      });
  }, [key, show, keep]);

  const look = useCallback(
    () =>
      get<T>(key).then(
        (data) => {
          show({ status: "ready", data });
          setMiss(null);
        },
        (error: unknown) => {
          // The report on screen is still the newest there is.
          setMiss({ path: key, message: failure(error) });
        },
      ),
    [key, show],
  );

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
            show({ status: "ready", data });
            setMiss(null);
          },
          (error: unknown) => {
            setFailed({ path: key, message: failure(error) });
          },
        )
        .finally(() => {
          setActing(false);
        });
    },
    [key, show],
  );

  useEffect(() => {
    const heard = () => {
      setLost({ path: key, reread: false });
    };
    window.addEventListener(ANSWER_LOST, heard);
    return () => {
      window.removeEventListener(ANSWER_LOST, heard);
    };
  }, [key]);

  const readAgain = useCallback(
    () =>
      get<T>(key).then(
        (data) => {
          show({ status: "ready", data });
          setMiss(null);
          // A form sent while this was read, and lost too, is read for again.
          setLost((now) => (now === lost ? { path: key, reread: true } : now));
        },
        () => {
          // The form has said what to check. The next read is a few seconds away.
        },
      ),
    [key, show, lost],
  );
  const lostHere = lost?.path === key ? lost : null;
  useFollow(lostHere?.reread === false ? LOST_SECONDS : null, readAgain);

  // A report for another path is the last page's: this one is still loading.
  const report: Report<T> = held?.path === key ? held.report : { status: "loading" };
  const actionError = failed?.path === key ? failed.message : null;
  const missed = miss?.path === key ? miss.message : null;
  const reread = lostHere?.reread ?? null;
  return { report, reloading, reload, again, look, missed, acting, actionError, act, reread };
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
