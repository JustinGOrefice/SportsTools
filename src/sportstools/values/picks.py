"""The rookie draft picks each team of a dynasty league holds, and what each is worth there.

- **Which picks there are.** Every team begins with one pick in each round of each rookie
  draft. Sleeper lists only those that changed hands, each with the team that has it now, so
  any other pick is still its first owner's. The drafts counted are the next `DRAFTS_AHEAD`,
  and any later one that a traded pick listed here is from: one of a round the draft has, that
  began with a team of the league and that a team of it has now.
- **Which draft is next.** A league's draft for its own season, until it is held, and from
  then on the next season's. Sleeper goes on listing the traded picks of drafts already held,
  which are left out here. Once a season's first game has kicked off its draft is over,
  whatever Sleeper lists. While a draft is under way the picks already made are left out.
- **How many rounds.** The league's setting, which Sleeper sends and does not document, or
  the rounds of the league's latest draft when that was short enough to be a rookie draft. A
  league with neither has no pick valued.
- **Where in a round.** A pick has its first owner's place in the round. It is known once the
  draft's order is set, and in a snake draft it turns round in the even rounds. The owner may
  also say which place they expect.
- **Where it is likely to fall.** Until the order is set, the next draft's picks are taken to
  go in the reverse of the regular season's standings, the worst record first, which Sleeper
  does not document: each pick counts the places its first owner may finish in, with their
  chances (`DraftStandings`). The picks of a later draft, or of the next where the standings
  cannot be read, could fall anywhere in their round as far as the tool knows.
- **What a pick is worth** is its later value from `rookies.py`, on the scale of a player's,
  from its number in the whole draft: `(round - 1) * teams + place`. With no place known it is
  the average over the places it may have, each by its chance, and the plain average over the
  round when every place is as likely as any other.

An auction has no picks. The draft that begins a new dynasty league fills whole rosters, so
its picks are not rookie picks, and they are not valued either.
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from sportstools.sleeper import SleeperClient
from sportstools.sleeper.models import (
    LINEAR_DRAFT,
    SNAKE_DRAFT,
    Draft,
    League,
    TradedPick,
)
from sportstools.values.rookies import pick_worths
from sportstools.values.worth import Replacement

# How many rookie drafts ahead a team's picks are listed for: as far as Sleeper lets teams
# trade them.
DRAFTS_AHEAD = 3

# A draft with more rounds than this fills whole rosters, so it is not a rookie draft.
MOST_ROOKIE_ROUNDS = 10


@dataclass(frozen=True)
class RookiePick:
    """One pick of a rookie draft still to come."""

    season: int
    round: int
    # The roster it began with, whose place in the round it has, and that team's name.
    first_owner: int
    team: str
    # The roster that has it now.
    holder: int
    # Its place in the round, from 1. None until the draft's order is set.
    place: int | None = None
    # Whether the owner said that place, in place of the draft's order.
    expected: bool = False
    # The chance of each place in the round it may have, from the standings, while its place
    # is not known. Empty when every place in the round is as likely as any other.
    chances: tuple[tuple[int, float], ...] = ()

    @property
    def pick_id(self) -> str:
        """What the web app names it by. No Sleeper player id has this form."""
        return f"pick-{self.season}-{self.round}-{self.first_owner}"

    @property
    def is_own(self) -> bool:
        """Whether the team that has it is the one it began with."""
        return self.holder == self.first_owner

    @property
    def name(self) -> str:
        """The pick as a trade can name it among the picks of the team that has it: "2027 1st",
        or "2027 1.03" once its place is known, with the team it began with where another team
        has it."""
        return self.short if self.is_own else self.full_name

    @property
    def full_name(self) -> str:
        """The pick with the team it began with, whoever has it."""
        return f"{self.short} from {self.team}"

    @property
    def short(self) -> str:
        """The pick without the team it began with."""
        if self.place is None or self.expected:
            return f"{self.season} {ordinal(self.round)}"
        return f"{self.season} {self._numbered()}"

    @property
    def likely_place(self) -> int | None:
        """The one place the standings leave it, while the draft's order is not set. None
        when they leave more than one, or say nothing."""
        if self.place is not None:
            return None
        places = [place for place, chance in self.chances if chance > 0]
        return places[0] if len(places) == 1 else None

    @property
    def described(self) -> str:
        """The pick as the reports show it: its name, with any place the owner said, or the
        one the standings leave it."""
        if self.expected:
            return f"{self.name} (as {self._numbered()})"
        if (likely := self.likely_place) is not None:
            return f"{self.name} (likely {self._numbered(likely)})"
        return self.name

    def _numbered(self, place: int | None = None) -> str:
        return f"{self.round}.{place or self.place:02}"

    @property
    def from_standings(self) -> bool:
        """Whether where it may fall comes from the standings, not from the whole round."""
        return self.place is None and bool(self.chances)

    def numbers(self, teams: int) -> list[tuple[int, float]]:
        """The numbers it may have in the whole draft, from 1, with a pick a round for each of
        `teams`, and the chance of each: its own once its place is known, the places the
        standings leave it, or else every place in its round alike."""
        first = (self.round - 1) * teams
        if self.place is not None:
            return [(first + self.place, 1.0)]
        if self.chances:
            return [(first + place, chance) for place, chance in self.chances if chance > 0]
        return [(first + place, 1 / teams) for place in range(1, teams + 1)]


@dataclass(frozen=True)
class PickValue:
    """What a rookie pick is worth in a league, on the scale of a player's later value."""

    pick: RookiePick
    # The average over the places it may have in its round, each by its chance.
    later: float
    # What it is worth at the last of those places and at the first: the same once its place
    # is known.
    lowest: float
    highest: float


@dataclass(frozen=True)
class LeaguePicks:
    """The rookie picks of a league still to be made, by draft, round and first owner."""

    # Each team's name, by its roster's number.
    names: Mapping[int, str]
    picks: tuple[RookiePick, ...] = ()
    # Why some of the picks, or all of them, have no value here, in words. Empty when every
    # one has.
    missing: tuple[str, ...] = ()

    @property
    def teams(self) -> int:
        """How many picks a round has: one for each team."""
        return len(self.names)

    def held_by(self, roster_id: int | None) -> tuple[RookiePick, ...]:
        """The picks a team has, its own of each round before the ones it traded for."""
        found = [pick for pick in self.picks if pick.holder == roster_id]
        return tuple(sorted(found, key=lambda pick: (pick.season, pick.round, not pick.is_own)))


@dataclass(frozen=True)
class TeamPicks:
    """The owner's rookie picks in one league, and why any have no value here."""

    values: tuple[PickValue, ...] = ()
    missing: tuple[str, ...] = ()


def ordinal(number: int) -> str:
    """A place or a round as it is said: "1st"."""
    if 10 <= number % 100 <= 20:  # noqa: PLR2004 - 11th to 13th, not 11st to 13rd
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def value_picks(
    picks: Sequence[RookiePick], teams: int, replacements: Mapping[str, Replacement]
) -> tuple[PickValue, ...]:
    """What each pick is worth in a league of `teams` teams.

    `replacements` is the league's replacement player at each position by points a game,
    which a player's later value goes by too, whether or not the season is over.
    """
    if not picks:
        return ()
    numbers = {number for pick in picks for number, _ in pick.numbers(teams)}
    worths = pick_worths(sorted(numbers), replacements)
    found = []
    for pick in picks:
        each = [(worths[number].later, chance) for number, chance in pick.numbers(teams)]
        total = sum(chance for _, chance in each)
        later = sum(worth * chance for worth, chance in each) / total
        lowest, highest = min(worth for worth, _ in each), max(worth for worth, _ in each)
        found.append(PickValue(pick, later, lowest, highest))
    return tuple(found)


def capped(cap: int) -> str:
    """Why no pick has a value where only some of the later seasons count."""
    seasons = "1 season" if cap == 1 else f"{cap} seasons"
    return (
        "A rookie pick has no value when only some of the seasons to come are counted: what is "
        f"known is what a rookie is worth over his whole career, not over {seasons}."
    )


NO_ROUNDS = (
    "No rookie pick has a value here: Sleeper does not say how many rounds this league's "
    "rookie draft has."
)


def _auction(seasons: Iterable[int]) -> str:
    listed = [str(season) for season in seasons]
    years = listed[0] if len(listed) == 1 else f"{', '.join(listed[:-1])} and {listed[-1]}"
    return f"No rookie pick is listed for {years}: the rookie draft is an auction, without picks."


def _first_draft(season: int) -> str:
    return (
        f"No pick of the {season} draft has a value here: it is the league's first and fills "
        "whole rosters, so its picks are not rookie picks."
    )


def _is_short(draft: Draft) -> bool:
    return 0 < (draft.settings.rounds or 0) <= MOST_ROOKIE_ROUNDS


def _latest_short(drafts: Iterable[Draft]) -> Draft | None:
    """The latest of a league's drafts short enough to be a rookie draft."""
    return next((draft for draft in drafts if _is_short(draft)), None)


def rookie_rounds(league: League, drafts: Iterable[Draft]) -> int | None:
    """How many rounds a league's rookie draft has. None when Sleeper does not say."""
    stated = league.settings.draft_rounds or 0
    if 0 < stated <= MOST_ROOKIE_ROUNDS:
        return stated
    latest = _latest_short(drafts)
    return latest.settings.rounds if latest is not None else None


@dataclass(frozen=True)
class DraftStandings:
    """Where each team's picks in one rookie draft are likely to fall, from the standings of
    the season before it.

    The draft is taken to go in the reverse of the regular season's final standings: the
    team that finishes last picks first, and in a snake draft last in the even rounds. Sleeper
    does not document how a league sets its rookie draft's order, so this is what the tool
    assumes, and the reports say so.
    """

    # The draft's season.
    season: int
    # Each team's chance of each place in the final standings, from 1 for the best, by its
    # roster's number.
    finishes: Mapping[int, Mapping[int, float]]
    # Whether the draft is a snake one, which turns round in the even rounds.
    snake: bool = False

    def chances(self, roster: int, teams: int, number: int = 1) -> tuple[tuple[int, float], ...]:
        """A team's chance of each place in round `number`. Empty for a team the standings do
        not hold, or a place outside the round."""
        found = self.finishes.get(roster, {})
        turned = self.snake and number % 2 == 0
        places = (
            (finish if turned else teams + 1 - finish, chance)
            for finish, chance in found.items()
            if 1 <= finish <= teams
        )
        return tuple(sorted(places))


@dataclass(frozen=True)
class NextDraft:
    """A league's next rookie draft."""

    season: int
    # The draft itself, when Sleeper lists one still to be held for the season.
    draft: Draft | None = None
    # The season of a new league's first draft, still to come: its picks are not rookies'.
    first_draft: int | None = None


def next_draft(league: League, drafts: Sequence[Draft], *, begun: bool) -> NextDraft:
    """Which rookie draft of a league comes next. `drafts` are the league's, the latest first,
    and `begun` says whether a game of the league's season has kicked off."""
    season = int(league.season)
    listed = [draft for draft in drafts if draft.season == league.season]
    waiting = [draft for draft in listed if not draft.is_complete]
    if begun or (listed and not waiting):
        return NextDraft(season + 1)
    if not waiting:
        return NextDraft(season)
    draft = _latest_short(waiting) or waiting[0]
    # A renewed league's draft is a rookie draft, whatever rounds it is set up with so far.
    if (draft.settings.rounds or 0) > MOST_ROOKIE_ROUNDS and not league.previous_league_id:
        return NextDraft(season + 1, first_draft=season)
    return NextDraft(season, draft)


def _columns(draft: Draft | None) -> dict[int, int]:
    """The column of the draft board each roster has, once the order is set in a draft whose
    picks go in one."""
    if draft is None or not draft.draft_order or draft.type not in {LINEAR_DRAFT, SNAKE_DRAFT}:
        return {}
    return {
        roster: int(column)
        for column, roster in draft.slot_to_roster_id.items()
        if roster is not None and column.isdigit()
    }


def _place(draft: Draft | None, column: int | None, number: int, teams: int) -> int | None:
    """The place a column has in round `number`. None when the column is not known."""
    if draft is None or column is None or not 1 <= column <= teams:
        return None
    turned = draft.type == SNAKE_DRAFT and number % 2 == 0
    return teams + 1 - column if turned else column


def _holders(traded: Iterable[TradedPick]) -> dict[tuple[int, int, int], int | None]:
    """Who has each pick that changed hands, by its season, round and first owner: the first
    owner again, when it was traded back."""
    return {
        (int(pick.season), pick.round, pick.roster_id): pick.owner_id
        for pick in traded
        if pick.season.isdigit()
    }


def picks_to_come(  # noqa: PLR0913 - the drafts and what Sleeper and the standings say of them
    upcoming: NextDraft,
    rounds: int,
    names: Mapping[int, str],
    traded: Iterable[TradedPick],
    made: Collection[tuple[int, int]] = (),
    *,
    standings: DraftStandings | None = None,
) -> tuple[RookiePick, ...]:
    """Every pick of the rookie drafts to come, with who has it.

    `names` is each team's name by its roster's number, `traded` the league's picks that
    changed hands, and `made` the round and first owner of each pick the next draft has
    already used. `standings` say where the next draft's picks are likely to fall while its
    order is not set, when they are that draft's.
    """
    holders = _holders(traded)
    first, draft, columns = upcoming.season, upcoming.draft, _columns(upcoming.draft)
    # A later draft is counted only for a traded pick of it that the loop below lists, and not
    # every draft up to it.
    later = {
        season
        for (season, number, roster), holder in holders.items()
        if season >= first + DRAFTS_AHEAD
        and 1 <= number <= rounds
        and roster in names
        and holder in names
    }
    found = []
    for season in [*range(first, first + DRAFTS_AHEAD), *sorted(later)]:
        for number in range(1, rounds + 1):
            for roster, team in names.items():
                holder = holders.get((season, number, roster), roster)
                if holder is None or holder not in names:
                    continue
                if season == first and (number, roster) in made:
                    continue
                column = columns.get(roster) if season == first else None
                place = _place(draft, column, number, len(names))
                chances: tuple[tuple[int, float], ...] = ()
                if place is None and standings is not None and standings.season == season:
                    chances = standings.chances(roster, len(names), number)
                pick = RookiePick(season, number, roster, team, holder, place, chances=chances)
                found.append(pick)
    return tuple(found)


def _picks_made(client: SleeperClient, draft: Draft | None) -> set[tuple[int, int]]:
    """The round and the first owner of each pick already made in a draft under way."""
    if draft is None or draft.last_picked is None:
        return set()
    return {
        (pick.round, first)
        for pick in client.draft_picks(draft.draft_id)
        if (first := draft.first_owner(pick.draft_slot)) is not None
    }


def _auctions(seasons: Iterable[int], upcoming: NextDraft, drafts: Iterable[Draft]) -> list[int]:
    """The seasons whose rookie draft is an auction. A draft Sleeper does not list yet is taken
    to be held as the league's latest rookie draft is."""
    usual = _latest_short(drafts)
    found = []
    for season in sorted(seasons):
        draft = upcoming.draft if season == upcoming.season else None
        draft = draft or usual
        if draft is not None and draft.is_auction:
            found.append(season)
    return found


def league_picks(
    client: SleeperClient,
    league: League,
    names: Mapping[int, str],
    *,
    begun: bool,
    standings: Callable[[int], DraftStandings | None] | None = None,
) -> LeaguePicks:
    """The rookie picks each team of a dynasty league has, read from Sleeper.

    `names` is every team's name by its roster's number. `standings` gives, for a draft's
    season, where its picks are likely to fall, or None where it cannot tell: it is asked only
    about the next draft, and only while that draft's order is not set. An answer that cannot
    be read stops the report, as it does for the rosters: a team's picks left out without a
    word would look as if it had none.
    """
    drafts = client.drafts(league.league_id)
    upcoming = next_draft(league, drafts, begun=begun)
    missing = [] if upcoming.first_draft is None else [_first_draft(upcoming.first_draft)]
    rounds = rookie_rounds(league, drafts)
    if rounds is None:
        return LeaguePicks(names, missing=(*missing, NO_ROUNDS))
    if upcoming.draft is not None:
        # Only the call for one draft says which roster has each column.
        upcoming = NextDraft(upcoming.season, client.draft(upcoming.draft.draft_id))
    made = _picks_made(client, upcoming.draft)
    traded = client.traded_picks(league.league_id)
    likely = None
    if standings is not None and not _columns(upcoming.draft):
        likely = standings(upcoming.season)
    if likely is not None:
        # A draft Sleeper does not list yet is taken to go as the league's latest rookie draft.
        draft = upcoming.draft or _latest_short(drafts)
        likely = replace(likely, snake=draft is not None and draft.type == SNAKE_DRAFT)
    picks = picks_to_come(upcoming, rounds, names, traded, made, standings=likely)
    auctions = _auctions({pick.season for pick in picks}, upcoming, drafts)
    if auctions:
        missing.append(_auction(auctions))
    left = tuple(pick for pick in picks if pick.season not in auctions)
    return LeaguePicks(names, left, tuple(missing))
