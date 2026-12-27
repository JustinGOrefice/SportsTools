import { useState } from "react";

import { paths } from "./api";
import {
  Card,
  DataTable,
  Figures,
  Lines,
  Loaded,
  Notes,
  Outline,
  PlayerName,
  Prose,
  ReloadButton,
  Tag,
  WeekPicker,
} from "./components";
import { Field } from "./forms";
import { describe, points } from "./format";
import { go, links } from "./router";
import type { LeagueTab, Picks } from "./router";
import type {
  BenchCall,
  Call,
  Change,
  League,
  Lineup,
  LineupPage,
  Matchup,
  MatchupPage,
  Playoffs,
  PlayoffsPage,
  Race,
  Side,
  Starter,
  Survival,
  Trade,
  TradePage,
  TradePick,
  TradePlayer,
  TradeSide,
  Values,
  ValuesPage,
  Waivers,
  WaiversPage,
} from "./types";
import { useReport } from "./useReport";

function CallCard({ call }: { call: Call }) {
  if (call.player === null) {
    return (
      <Card label={call.slot} changed={call.changed} reasons={call.reasons}>
        <span className="name">Nobody available</span>
      </Card>
    );
  }
  const verdict = call.locked ? "locked" : call.confidence_text;
  return (
    <Card label={call.slot} changed={call.changed} reasons={call.reasons}>
      <PlayerName player={call.player}>
        {call.changed && <Tag kind="new">New</Tag>}
        {call.coin_flip && <Tag kind="flip">Coin flip</Tag>}
      </PlayerName>
      <Figures player={call.player} verdict={verdict} />
    </Card>
  );
}

function BenchCard({ call }: { call: BenchCall }) {
  const reasons = call.verdict ? [`${call.verdict}.`, ...call.reasons] : call.reasons;
  return (
    <Card label="Bench" reasons={reasons}>
      <PlayerName player={call.player}>
        {call.coin_flip && <Tag kind="flip">Coin flip</Tag>}
      </PlayerName>
      <Figures player={call.player} />
    </Card>
  );
}

/** Who to start and who to sit, with any starters who change slot to make room. */
function ChangeList({ changes }: { changes: Change[] }) {
  return (
    <>
      <ul>
        {changes.map((change) => (
          <li key={change.text}>
            <Prose text={change.text} />
            {change.room.map((step) => (
              // A starter changing slot to make room. He starts either way.
              <div key={step} className="soft">
                <Prose text={step} />
              </div>
            ))}
          </li>
        ))}
      </ul>
      <p className="soft">The tool cannot change your lineup. Make these in Sleeper.</p>
    </>
  );
}

function LineupSection({ lineup }: { lineup: Lineup }) {
  return (
    <>
      <p>
        <strong>
          <Prose text={lineup.summary} />
        </strong>
      </p>
      {lineup.changes.length > 0 && (
        <section>
          <h2>Changes from your current lineup</h2>
          <ChangeList changes={lineup.changes} />
        </section>
      )}
      <section>
        <h2>Recommended lineup</h2>
        <ul className="cards">
          {lineup.calls.map((call, index) => (
            // A league can have two slots of the same name, so the position tells them apart.
            <CallCard key={`${call.slot}-${String(index)}`} call={call} />
          ))}
        </ul>
      </section>
      {lineup.bench.length > 0 && (
        <section>
          <h2>Bench</h2>
          <ul className="cards">
            {lineup.bench.map((call) => (
              <BenchCard key={call.player.player_id} call={call} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function WaiverSection({ waivers }: { waivers: Waivers }) {
  return (
    <>
      <section>
        <h2>{waivers.heading}</h2>
        {waivers.no_move !== null ? (
          <p>
            <Prose text={waivers.no_move} />
          </p>
        ) : (
          <>
            <p className="soft">
              <Prose text={waivers.intro} />
            </p>
            <ul className="cards">
              {waivers.targets.map((target, index) => (
                <Card
                  key={target.player.player_id}
                  label={`Add ${String(index + 1)}`}
                  reasons={[
                    ...(target.drop ? [`Drop ${describe(target.drop)}.`] : []),
                    ...target.reasons,
                  ]}
                >
                  <PlayerName player={target.player}>
                    {target.trending && <Tag kind="new">Trending</Tag>}
                  </PlayerName>
                  <span className="figures">{target.verdict}</span>
                </Card>
              ))}
            </ul>
          </>
        )}
        {waivers.keeper_note !== null && (
          <p className="soft">
            <Prose text={waivers.keeper_note} />
          </p>
        )}
      </section>
      {waivers.watched.length > 0 && (
        <section>
          <h2>Most added on Sleeper and free in this league</h2>
          <ul className="cards">
            {waivers.watched.map((watched) => (
              <Card key={watched.player.player_id} label="Trending" reasons={[watched.note]}>
                <PlayerName player={watched.player} />
                <Figures player={watched.player} />
              </Card>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/**
 * A starter and the points his slot counts for. Once his game has kicked off those are not
 * his projection, so they are shown with the engine's words for what they are.
 */
function StarterCard({ starter }: { starter: Starter }) {
  return (
    <Card label={starter.slot} reasons={[]}>
      {starter.player === null ? (
        <span className="name">Nobody</span>
      ) : (
        <PlayerName player={starter.player} />
      )}
      <span className="figures">
        {points(starter.points)}
        {starter.spread !== null && <span className="soft"> ± {points(starter.spread)}</span>}
        {starter.label && (
          <>
            {" · "}
            <strong>{starter.label}</strong>
          </>
        )}
      </span>
    </Card>
  );
}

function SideSection({ side }: { side: Side }) {
  return (
    <section>
      <h2>{side.title}</h2>
      <ul className="cards">
        {side.starters.map((starter, index) => (
          // A league can have two slots of the same name, so the position tells them apart.
          <StarterCard key={`${starter.slot}-${String(index)}`} starter={starter} />
        ))}
      </ul>
    </section>
  );
}

function MatchupSection({ matchup }: { matchup: Matchup }) {
  const [lead = "", ...rest] = matchup.headline;
  return (
    <>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      {matchup.cautions.length > 0 && (
        <ul className="soft">
          {matchup.cautions.map((caution) => (
            <li key={caution}>
              <Prose text={caution} />
            </li>
          ))}
        </ul>
      )}
      {matchup.changes.length > 0 && (
        <section>
          <h2>The start/sit changes</h2>
          <ChangeList changes={matchup.changes} />
        </section>
      )}
      <section>
        <h2>A riskier or steadier choice</h2>
        <Lines lines={matchup.risk} />
      </section>
      <SideSection side={matchup.mine} />
      <SideSection side={matchup.theirs} />
    </>
  );
}

/** The chance to survive the week's cut, in place of the chance to win a matchup. */
function SurvivalSection({ survival }: { survival: Survival }) {
  const [lead = "", ...rest] = survival.headline;
  return (
    <>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      <ul className="soft">
        {survival.cautions.map((caution) => (
          <li key={caution}>
            <Prose text={caution} />
          </li>
        ))}
      </ul>
      {survival.changes.length > 0 && (
        <section>
          <h2>The start/sit changes</h2>
          <ChangeList changes={survival.changes} />
        </section>
      )}
      <section>
        <h2>A riskier or steadier choice</h2>
        <Lines lines={survival.risk} />
      </section>
      <section>
        <p>
          <Prose text={survival.table_lead} />
        </p>
        <DataTable table={survival.table} label={survival.table_lead} className="chances" />
      </section>
      <SideSection side={survival.mine} />
    </>
  );
}

function PlayoffsSection({ playoffs }: { playoffs: Playoffs }) {
  const [lead = "", ...rest] = playoffs.headline;
  return (
    <>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      {playoffs.cautions.length > 0 && (
        <ul className="soft">
          {playoffs.cautions.map((caution) => (
            <li key={caution}>
              <Prose text={caution} />
            </li>
          ))}
        </ul>
      )}
      {playoffs.table.rows.length > 0 && (
        <section>
          <p>
            <Prose text={playoffs.table_lead} />
          </p>
          <DataTable table={playoffs.table} label={playoffs.table_lead} className="chances" />
        </section>
      )}
      {playoffs.bracket.length > 0 && (
        <section aria-label={playoffs.bracket_lead}>
          <p>
            <Prose text={playoffs.bracket_lead} />
          </p>
          <ul>
            {playoffs.bracket.map((match) => (
              <li key={match}>
                <Prose text={match} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function RaceSection({ race }: { race: Race }) {
  const [lead = "", ...rest] = race.headline;
  return (
    <section>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      <p>
        <Prose text={race.table_lead} />
      </p>
      <DataTable table={race.table} label={race.table_lead} className="chances" />
    </section>
  );
}

/** Your team, with its record and the week shown, if the page is of one. */
function Team({ league, week }: { league: League; week: number | null }) {
  if (league.team_name === null) return <p>You have no team in this league.</p>;
  return (
    <p className="soft">
      {league.team_name}
      {league.record && ` · ${league.record}`}
      {week !== null && ` · week ${String(week)}`}
    </p>
  );
}

/** Chooses the week, unless the season is over and there is none to choose. */
function PageWeek({
  page,
  to,
}: {
  page: { week: number | null; weeks: number[]; current_week: number | null };
  to: (week?: number) => string;
}) {
  if (page.week === null || page.current_week === null) return null;
  return <WeekPicker weeks={page.weeks} current={page.current_week} week={page.week} to={to} />;
}

/** How old the injury statuses and projections are, as a warning when the statuses are not current. */
function DataAge({ lines, stale }: { lines: string[]; stale: boolean }) {
  if (lines.length === 0) return null;
  if (!stale) return <Lines lines={lines} soft />;
  return (
    <div className="card warning">
      <Lines lines={lines} />
    </div>
  );
}

interface TabProps {
  leagueId: string;
  /** The week the address asks for, or undefined for this week. */
  week: number | undefined;
}

function LineupTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<LineupPage>(paths.lineup(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={week === undefined ? undefined : { href: links.lineup(leagueId), text: "Show this week" }}
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <WeekPicker
            weeks={page.weeks}
            current={page.current_week}
            week={page.week}
            to={(chosen) => links.lineup(leagueId, chosen)}
          />
          <DataAge lines={page.data_age} stale={page.stale} />
          {page.lineup !== null && <LineupSection lineup={page.lineup} />}
          {/* Without a team, the line under the heading has said so already. */}
          {page.lineup === null && page.league.team_name !== null && page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

function MatchupTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<MatchupPage>(paths.matchup(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={
        week === undefined ? undefined : { href: links.matchup(leagueId), text: "Show this week" }
      }
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <WeekPicker
            weeks={page.weeks}
            current={page.current_week}
            week={page.week}
            to={(chosen) => links.matchup(leagueId, chosen)}
          />
          {page.matchup !== null && <MatchupSection matchup={page.matchup} />}
          {page.survival !== null && <SurvivalSection survival={page.survival} />}
          {/* Without a team, the line under the heading has said so already. */}
          {page.matchup === null && page.league.team_name !== null && page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

function WaiversTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<WaiversPage>(paths.waivers(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={
        week === undefined ? undefined : { href: links.waivers(leagueId), text: "Show this week" }
      }
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <PageWeek page={page} to={(chosen) => links.waivers(leagueId, chosen)} />
          {page.waivers !== null && <WaiverSection waivers={page.waivers} />}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

/** The chance to win the title. It is always from this week, so there is no week to pick. */
function PlayoffsTab({ leagueId }: { leagueId: string }) {
  const { report, reloading, reload } = useReport<PlayoffsPage>(paths.playoffs(leagueId));
  return (
    <Loaded report={report}>
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          {page.race !== null && <RaceSection race={page.race} />}
          {page.race_skipped !== null && (
            <p>
              <Prose text={page.race_skipped} />
            </p>
          )}
          {page.playoffs !== null && <PlayoffsSection playoffs={page.playoffs} />}
          {/* Without a team, the line under the heading has said so already. */}
          {page.playoffs === null && page.league.team_name !== null && page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

/** What a trade can give or get, by the id the address and the service know it by. */
interface Item {
  id: string;
  text: string;
}

/** What one team can put in a trade: its players, then its rookie picks. */
function items(players: TradePlayer[], picks: TradePick[]): Item[] {
  return [
    ...players.map((player) => ({ id: player.player_id, text: player.text })),
    ...picks.map((pick) => ({ id: pick.pick_id, text: pick.text })),
  ];
}

/** The ids of those ticked, in the order their team lists them. */
function ticked(listed: Item[], chosen: Set<string>): string[] {
  return listed.filter((item) => chosen.has(item.id)).map((item) => item.id);
}

/** A box for each player and each rookie pick of one side of a trade, ticked when it is in it. */
function TradeChecks({
  legend,
  listed,
  chosen,
  set,
}: {
  legend: string;
  listed: Item[];
  chosen: Set<string>;
  set: (chosen: Set<string>) => void;
}) {
  return (
    <fieldset className="trade-side">
      <legend>{legend}</legend>
      {listed.map((item) => (
        <label key={item.id} className="check">
          <input
            type="checkbox"
            checked={chosen.has(item.id)}
            onChange={(event) => {
              const next = new Set(chosen);
              if (event.target.checked) next.add(item.id);
              else next.delete(item.id);
              set(next);
            }}
          />{" "}
          {item.text}
        </label>
      ))}
    </fieldset>
  );
}

/**
 * Picks a trade: the team to trade with, the players and rookie picks of yours to give and
 * those of theirs to get. Looking at it puts them in the address, which asks the service for
 * the trade, so a reload or a shared link shows the same one.
 */
function TradeForm({
  page,
  yours,
  leagueId,
  week,
}: {
  page: TradePage;
  yours: TradePlayer[];
  leagueId: string;
  week: number | undefined;
}) {
  // The team that has what the address asks to get, or the only other team there is.
  const asked = page.teams.find((team) =>
    items(team.players, team.picks).some((item) => page.get.includes(item.id)),
  );
  const only = page.teams.length === 1 ? page.teams[0] : undefined;
  const [teamId, setTeamId] = useState<number | null>((asked ?? only)?.roster_id ?? null);
  const [give, setGive] = useState(() => new Set(page.give));
  const [get, setGet] = useState(() => new Set(page.get));
  const team = page.teams.find((found) => found.roster_id === teamId);
  const mine = items(yours, page.your_picks);
  const theirs = team ? items(team.players, team.picks) : [];
  const picks: Picks = { give: ticked(mine, give), get: ticked(theirs, get) };
  return (
    <form
      className="bet-form"
      onSubmit={(event) => {
        event.preventDefault();
        go(links.trade(leagueId, week, picks));
      }}
    >
      <Field id="trade-team" label="Trade with">
        <select
          id="trade-team"
          value={teamId ?? ""}
          onChange={(event) => {
            setTeamId(Number(event.target.value));
            // What is got comes from the team picked, so a new team starts with none of it.
            setGet(new Set());
          }}
        >
          {teamId === null && (
            <option value="" disabled>
              Pick a team
            </option>
          )}
          {page.teams.map((other) => (
            <option key={other.roster_id} value={other.roster_id}>
              {other.name}
            </option>
          ))}
        </select>
      </Field>
      <TradeChecks legend="You give" listed={mine} chosen={give} set={setGive} />
      {team && (
        <TradeChecks
          legend={`You get from ${team.name}`}
          listed={theirs}
          chosen={get}
          set={setGet}
        />
      )}
      <button type="submit" disabled={picks.give.length === 0 || picks.get.length === 0}>
        Look at this trade
      </button>
    </form>
  );
}

/** What a trade does for one team, as a card with its weeks, drops and pickups under it. */
function sideItem(side: TradeSide) {
  return { text: side.heading, items: side.lines.map((line) => ({ text: line, items: [] })) };
}

/** A trade's worth to both teams in it, in the engine's words, as `sportstools trade` prints it. */
function TradeSection({ trade }: { trade: Trade }) {
  return (
    <section aria-label="The trade">
      <div className="card">
        <Lines lines={trade.lead} />
        <p>
          <strong>
            <Prose text={trade.verdict} />
          </strong>
        </p>
      </div>
      <Outline items={[sideItem(trade.yours), sideItem(trade.theirs)]} />
      <h2>{trade.values_title}</h2>
      <DataTable table={trade.values} label={trade.values_title} className="trade-values" />
      <Lines lines={trade.values_lines} soft />
    </section>
  );
}

/**
 * Looks at a trade, as `sportstools trade` does: pick the players and any rookie picks, then
 * the service says what the trade does for both teams. What is picked stays in the address.
 */
function TradeTab({ leagueId, week, picks }: TabProps & { picks: Picks }) {
  const { report, reloading, reload } = useReport<TradePage>(paths.trade(leagueId), {
    week,
    give: picks.give,
    get: picks.get,
  });
  return (
    <Loaded
      report={report}
      back={
        week === undefined ? undefined : { href: links.trade(leagueId), text: "Show this week" }
      }
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <PageWeek page={page} to={(chosen) => links.trade(leagueId, chosen, picks)} />
          {page.counted !== null && (
            <p>
              <Prose text={page.counted} />
            </p>
          )}
          {page.yours !== null && page.teams.length > 0 && (
            <TradeForm
              key={`${page.give.join(",")}/${page.get.join(",")}`}
              page={page}
              yours={page.yours}
              leagueId={leagueId}
              week={week}
            />
          )}
          {page.missing_picks.length > 0 && <Lines lines={page.missing_picks} soft />}
          {page.refused !== null && (
            <p className="error" role="alert">
              <Prose text={page.refused} />
            </p>
          )}
          {page.trade !== null && <TradeSection trade={page.trade} />}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

// How many more of the league's most valuable players the link under them lists.
const MORE = 20;

/** A league's player values, in the engine's words and figures, as `sportstools values` lists them. */
function ValuesSection({ values, more }: { values: Values; more: (top: number) => string }) {
  const shown = values.best.rows.length;
  const left = Math.min(MORE, values.valued - shown);
  return (
    <section aria-label="Player values">
      <Lines lines={values.lead} />
      <h2>{values.yours_title}</h2>
      <DataTable table={values.yours} label={values.yours_title} className="values" />
      {values.unvalued !== null && <p className="soft">{values.unvalued}</p>}
      {values.picks !== null && (
        <>
          <h2>{values.picks.title}</h2>
          {values.picks.table !== null && (
            <DataTable
              table={values.picks.table}
              label={values.picks.title}
              className="values"
            />
          )}
          <Lines lines={values.picks.lines} soft />
        </>
      )}
      <h2>{values.best_title}</h2>
      <DataTable table={values.best} label={values.best_title} className="values ranked held" />
      {left > 0 && (
        <p>
          <a href={more(shown + left)}>Show {left} more</a>
        </p>
      )}
    </section>
  );
}

/**
 * Each player's value in the league, as `sportstools values` lists them. How many of the
 * league's most valuable players are listed stays in the address.
 */
function ValuesTab({ leagueId, week, top }: TabProps & { top: number | undefined }) {
  const { report, reloading, reload } = useReport<ValuesPage>(paths.values(leagueId), {
    week,
    top,
  });
  return (
    <Loaded
      report={report}
      back={
        week === undefined
          ? undefined
          : { href: links.values(leagueId, undefined, top), text: "Show this week" }
      }
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <PageWeek page={page} to={(chosen) => links.values(leagueId, chosen, top)} />
          {/* Without a team, the line under the heading has said so already. */}
          {page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
          )}
          {page.values !== null && (
            <ValuesSection
              values={page.values}
              more={(more) => links.values(leagueId, week, more)}
            />
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

const TABS: [LeagueTab, string][] = [
  ["lineup", "Lineup"],
  ["matchup", "Matchup"],
  ["waivers", "Waivers"],
  ["playoffs", "Playoffs"],
  ["trade", "Trade"],
  ["values", "Values"],
];

const NO_PICKS: Picks = { give: [], get: [] };

function Tab({
  tab,
  leagueId,
  week,
  picks,
  top,
}: TabProps & { tab: LeagueTab; picks: Picks; top: number | undefined }) {
  switch (tab) {
    case "lineup":
      return <LineupTab leagueId={leagueId} week={week} />;
    case "matchup":
      return <MatchupTab leagueId={leagueId} week={week} />;
    case "waivers":
      return <WaiversTab leagueId={leagueId} week={week} />;
    case "playoffs":
      return <PlayoffsTab leagueId={leagueId} />;
    case "trade":
      return <TradeTab leagueId={leagueId} week={week} picks={picks} />;
    case "values":
      return <ValuesTab leagueId={leagueId} week={week} top={top} />;
  }
}

export function LeaguePage({
  leagueId,
  tab,
  week,
  picks = NO_PICKS,
  top,
}: TabProps & { tab: LeagueTab; picks?: Picks; top?: number }) {
  return (
    <main>
      <nav className="tabs" aria-label="League">
        {TABS.map(([name, label]) => (
          <a
            key={name}
            href={links[name](leagueId, week)}
            aria-current={tab === name ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>
      <Tab tab={tab} leagueId={leagueId} week={week} picks={picks} top={top} />
    </main>
  );
}
