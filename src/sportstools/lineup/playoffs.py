"""The chance to win a league's championship, through its playoff bracket.

Sleeper's winners bracket lists each playoff match: its round, its two teams or the
matches whose winners fill it, and its winner once it is decided. It also holds the games
for third and fifth place, whose teams come from losers. The title game is the last match
a team reaches by winning every match before it.

A round lasts one week or two, by the league's settings, and a match goes to the team that
scores more over the round. A team's score in a week is treated as the chance to win a
matchup treats it (`matchup.py`): the sum of its starters' scores, each normal around his
projection, with two players in one game linked. The weeks are independent of each other,
so a round over two weeks adds them, and so are the rounds. With that, the chance to win
the title is exact without a simulation: the chance that a team reaches a match, times the
chance that it beats each team that may meet it there, weighted by the chance that team
does.

A league that re-seeds its bracket after each round pairs the best seed left with the worst
in every round after the first, so who meets whom in a round depends on how the whole round
before ended, not on each match alone. `reseeded_odds` goes over every way each round may
end instead, which is exact too.

First, second and third place are the ones that count, by the owner's rule. `place_weeks`
gives the weeks a team may still play for one of them in: those of its matches on the way to
the title, and of the game for third place.
"""

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from sportstools.lineup.confidence import chance_to_outscore
from sportstools.lineup.guillotine import cuts
from sportstools.lineup.matchup import Basis, Entry, Side, gap
from sportstools.sleeper.models import (
    TWO_WEEK_FINAL,
    TWO_WEEK_ROUNDS,
    BracketMatch,
    League,
    LeagueSettings,
    Roster,
)

# The chance that the first team outscores the second over a round's weeks: the weeks,
# then the two teams' roster ids.
Duel = Callable[[tuple[int, ...], int, int], float]

# How close to 0 or 1 a round's chance may come while points are still to be scored. A team
# far behind has a chance too small for a float, but it is not out until the games are over.
UNDECIDED = 1e-12

# A league's last week when its settings do not say when its playoffs end, as in a league
# without playoffs: the last week of the fantasy season in most leagues. Week 18 counts in
# none of them.
FINAL_WEEK = 17

# The place Sleeper's bracket gives the game for third place.
THIRD_PLACE = 3


class Out(StrEnum):
    """What a team with no week left that counts can no longer do, as a report says it after
    the team: the places that count are the first three, as the owner chose on 2026-12-31,
    since they are paid."""

    PLAYOFFS = "can no longer make the playoffs"
    PLACES = "can no longer play for first, second or third place"
    # Of its league's last week, for the values alone: the week still counts in a lineup.
    KICKED_OFF = "has no game left to kick off"


@dataclass(frozen=True)
class TeamWeeks:
    """Which of the weeks a command looks at may still bring a team first, second or third
    place in its league, the places the owner counts."""

    # Those that count nothing for the team, such as one of its bye in the playoffs. Empty
    # when every week counts, and when none does.
    idle: tuple[int, ...] = ()
    # What the team can no longer do, when none of the weeks counts. None while one may.
    out: Out | None = None


# Every week counting, as in a league without playoffs.
EVERY_WEEK = TeamWeeks()


def round_weeks(start: int, round_type: int | None, rounds: int) -> dict[int, tuple[int, ...]]:
    """The weeks each round is played in, from the league's first week of playoffs."""
    weeks: dict[int, tuple[int, ...]] = {}
    week = start
    for number in range(1, rounds + 1):
        final = number == rounds
        length = (
            2 if round_type == TWO_WEEK_ROUNDS or (round_type == TWO_WEEK_FINAL and final) else 1
        )
        weeks[number] = tuple(range(week, week + length))
        week += length
    return weeks


def playoff_rounds(teams: int) -> int:
    """How many rounds a bracket of `teams` takes: the top seeds have byes when it is not full.

    Six teams take three rounds, as eight do, and four take two.
    """
    return max(0, teams - 1).bit_length()


def last_playoff_week(settings: LeagueSettings) -> int | None:
    """The week a league's final ends, from its settings. None when they do not say.

    The settings give the first week of the playoffs, how many teams make them and how many
    weeks a round lasts, so the bracket need not be read.
    """
    start = settings.playoff_week_start
    count = playoff_rounds(settings.playoff_teams or 0)
    if not start or not count:
        return None
    return round_weeks(start, settings.playoff_round_type, count)[count][-1]


def last_week(
    league: League, rosters: Sequence[Roster] | None = None, *, earliest: int | None = None
) -> int:
    """A league's last week: the week its final ends, or week 17 where its settings do not
    say, as in a league without playoffs. No week after it counts in the league.

    In a league that cuts a team each week it is the week its last two teams play, from its
    `rosters` where they are given and the league is in play, or else from its settings
    (`guillotine.cuts`, with `earliest`). Week 17 is the latest even there, since week 18
    counts in no league without playoffs.
    """
    found = cuts(league, rosters, earliest=earliest)
    if found is not None:
        return min(found.end, FINAL_WEEK)
    return last_playoff_week(league.settings) or FINAL_WEEK


def league_weeks(last: int, weeks: Iterable[int]) -> list[int]:
    """The weeks of `weeks` that count in a league whose last week is `last`, as `last_week`
    gives it or a review reads it: none after it."""
    return [week for week in weeks if week <= last]


def title_path(bracket: Sequence[BracketMatch]) -> list[BracketMatch]:
    """The matches a team reaches by winning, in the order they are played.

    The last of them is the title game. The games for third and fifth place, and any other
    match a team reaches by losing, are left out: by their sources, by the place they are
    played for, and, in a bracket that re-seeds and names no sources, by their teams.
    """
    path: dict[int, BracketMatch] = {}
    lost: set[int] = set()
    for match in sorted(bracket, key=lambda found: (found.round_number, found.number)):
        sources = [source for source in (match.team1_from, match.team2_from) if source]
        from_winners = all(source.loser is None and source.winner in path for source in sources)
        for_title = match.place is None or match.place == 1
        if from_winners and for_title and not lost & set(match.teams):
            path[match.number] = match
            if match.loser is not None:
                lost.add(match.loser)
    return list(path.values())


@dataclass(frozen=True)
class MatchOdds:
    """A match on the way to the title, with the chance each team plays in it and wins it."""

    match: BracketMatch
    weeks: tuple[int, ...]
    # The chance each team plays on each side of the match, and the chance each wins it.
    sides: tuple[Mapping[int, float], Mapping[int, float]]
    winning: Mapping[int, float]
    # In a bracket that re-seeds, a round whose teams Sleeper has not set yet: the chance
    # each team plays each other in it. Then `match` is the round's first match and stands
    # for the whole round, and `sides` are empty, since a team may land on either side.
    meets: Mapping[int, Mapping[int, float]] = field(default_factory=dict)

    @property
    def decided(self) -> bool:
        return self.match.winner is not None

    @property
    def whole_round(self) -> bool:
        """Whether it stands for a round whose pairings are not known yet."""
        return bool(self.meets)

    @property
    def playing(self) -> dict[int, float]:
        if self.meets:
            return {team: sum(found.values()) for team, found in self.meets.items()}
        first, second = self.sides
        return {**first, **second}

    def chance(self, team: int) -> float | None:
        """The chance a team wins the match if it plays in it. None when it cannot be there."""
        playing = self.playing.get(team, 0.0)
        return self.winning.get(team, 0.0) / playing if playing > 0 else None

    def opponents(self, team: int) -> dict[int, float]:
        """Who may meet a team in the match, each with the chance of it if the team plays."""
        if self.meets:
            found = self.meets.get(team, {})
            there = sum(found.values())
            return {other: chance / there for other, chance in found.items()} if there else {}
        first, second = self.sides
        if team in first:
            return dict(second)
        return dict(first) if team in second else {}


@dataclass(frozen=True)
class TitleOdds:
    """The matches on the way to the title, in the order they are played."""

    matches: tuple[MatchOdds, ...]

    @property
    def final(self) -> MatchOdds:
        return self.matches[-1]

    def title(self, team: int) -> float:
        return self.final.winning.get(team, 0.0)

    def reach_final(self, team: int) -> float:
        return self.final.playing.get(team, 0.0)

    def alive(self, team: int) -> bool:
        """Whether a team can still win the title."""
        return not self.final.decided and self.reach_final(team) > 0

    def next_match(self, team: int) -> MatchOdds | None:
        """The first match still to be decided that a team may play in."""
        return next(
            (odds for odds in self.matches if not odds.decided and odds.playing.get(team, 0) > 0),
            None,
        )

    def contenders(self) -> list[int]:
        """The teams that can still win the title, the likeliest first."""
        teams = [team for team in self.final.playing if self.alive(team)]
        return sorted(teams, key=lambda team: (-self.title(team), -self.reach_final(team), team))


def third_place(bracket: Iterable[BracketMatch]) -> BracketMatch | None:
    """The game for third place, by the place Sleeper gives it. None in a bracket without one."""
    return next((match for match in bracket if match.place == THIRD_PLACE), None)


def _both_set(match: BracketMatch) -> bool:
    return len(match.teams) == 2  # noqa: PLR2004 - both sides of a match


def has_lost(odds: TitleOdds, team: int) -> bool:
    """Whether a team has lost a match on the way to the title. Only a match whose two teams
    Sleeper has set counts, since in a bracket that re-seeds who meets whom is not known before
    then."""
    return any(
        _both_set(found.match) and team in found.match.teams and found.winning.get(team, 0.0) <= 0
        for found in odds.matches
    )


def settled(odds: TitleOdds, team: int) -> bool:
    """Whether where a team stands in the race for the title is known, even where the bracket
    names neither the teams of a later round nor where they come from: the final is decided,
    the team has lost a match on the way to it (`has_lost`), or it plays in none of them.

    Where a later round names nobody, `title_odds` puts nobody in it, so no team before it can
    reach the final, and `TitleOdds.alive` is false for a team that is still in.
    """
    in_bracket = any(team in found.playing for found in odds.matches)
    return odds.final.decided or not in_bracket or has_lost(odds, team)


def _may_play_for_third(odds: TitleOdds, third: BracketMatch, team: int) -> bool:
    """Whether a team may play in the game for third place: it is in it, or while Sleeper has
    yet to set both its teams, it may lose in the round before the final."""
    if team in third.teams:
        return True
    if _both_set(third):
        return False
    before = odds.final.match.round_number - 1
    return any(
        found.playing.get(team, 0.0) > found.winning.get(team, 0.0)
        for found in odds.matches
        if found.match.round_number == before
    )


def place_weeks(
    odds: TitleOdds,
    third: BracketMatch | None,
    weeks: Mapping[int, tuple[int, ...]],
    team: int,
) -> frozenset[int]:
    """The weeks a team may play for first, second or third place in, as far as `odds` tell:
    those of each match on the way to the title it may play in, and of the game for third
    place, `third`, where it may lose in the round before the final. `weeks` gives each round's
    weeks.

    Empty for a team that can reach neither the final nor that game: one that is not in the
    bracket, or that lost before then, or in the round before the final of a bracket without
    a game for third place. A team that has played one of the two is not among them, whatever
    came of it.
    """
    for_third = third is not None and _may_play_for_third(odds, third, team)
    if not for_third and odds.reach_final(team) <= 0:
        return frozenset()
    found = {
        week for match in odds.matches if match.playing.get(team, 0.0) > 0 for week in match.weeks
    }
    if third is not None and for_third:
        found.update(weeks.get(third.round_number, ()))
    return frozenset(found)


def _side(team: int | None, source: int | None, found: Mapping[int, MatchOdds]) -> dict[int, float]:
    """Who plays on one side of a match, each with the chance of being there."""
    if team is not None:
        return {team: 1.0}
    if source is not None and source in found:
        return dict(found[source].winning)
    return {}


def _winning(
    weeks: tuple[int, ...], first: Mapping[int, float], second: Mapping[int, float], duel: Duel
) -> dict[int, float]:
    """The chance each team wins a match that is still to be decided."""
    if not first or not second:
        # A side with nobody to fill it is a bye: the team on the other side goes through.
        return {**first, **second}
    winning = dict.fromkeys([*first, *second], 0.0)
    for one, there in first.items():
        for other, also in second.items():
            chance = duel(weeks, one, other)
            winning[one] += there * also * chance
            winning[other] += there * also * (1.0 - chance)
    return winning


def title_odds(
    path: Sequence[BracketMatch], weeks: Mapping[int, tuple[int, ...]], duel: Duel
) -> TitleOdds:
    """The chance each team plays in and wins each match on the way to the title.

    `path` is the bracket's matches as `title_path` gives them, which must hold at least the
    title game, and `weeks` gives each round's weeks.
    """
    found: dict[int, MatchOdds] = {}
    for match in path:
        played = weeks.get(match.round_number, ())
        first = _side(match.team1, match.team1_from.winner if match.team1_from else None, found)
        second = _side(match.team2, match.team2_from.winner if match.team2_from else None, found)
        if match.winner is not None:
            winning = {match.winner: 1.0}
        else:
            winning = _winning(played, first, second, duel)
        found[match.number] = MatchOdds(match, played, (first, second), winning)
    return TitleOdds(tuple(found.values()))


def _rounds(path: Sequence[BracketMatch]) -> dict[int, list[BracketMatch]]:
    rounds: dict[int, list[BracketMatch]] = {}
    for match in path:
        rounds.setdefault(match.round_number, []).append(match)
    return rounds


def _filled(matches: Sequence[BracketMatch]) -> bool:
    """Whether Sleeper has set both teams of every match in a round."""
    return all(match.team1 is not None and match.team2 is not None for match in matches)


def best_against_worst(teams: Iterable[int], seed: Mapping[int, int]) -> list[tuple[int, int]]:
    """A re-seeded round's pairs: the best seed left against the worst, and so on inwards."""
    ordered = sorted(teams, key=lambda team: (seed[team], team))
    return [(ordered[index], ordered[-1 - index]) for index in range(len(ordered) // 2)]


def _playing(
    first: Sequence[BracketMatch], following: Sequence[BracketMatch] | None, order: Sequence[int]
) -> frozenset[int]:
    """The teams in the bracket: those in the first round, and the best seeds left on byes.

    Every round after the first is full, so the teams that reach the second round are twice
    its matches, and those the first round's winners do not make up have byes.
    """
    first_teams = {team for match in first for team in match.teams}
    if following is None:
        return frozenset(first_teams)
    byes = 2 * len(following) - len(first)
    waiting = [team for team in order if team not in first_teams]
    if byes < 0 or len(waiting) < byes:
        msg = "the bracket's rounds do not fit a bracket of byes and full rounds"
        raise ValueError(msg)
    return frozenset(first_teams | set(waiting[:byes]))


# A round's pairs: two teams, or one team and nobody, a bye.
Pair = tuple[int | None, int | None]


@dataclass
class _Round:
    """A round, added up over every set of teams that may be left in it."""

    played: tuple[int, ...]
    duel: Duel
    # Who wins each match already decided, by its two teams.
    decided: Mapping[frozenset[int], int]
    meets: dict[int, dict[int, float]] = field(default_factory=dict)
    winning: dict[int, float] = field(default_factory=dict)
    # Who is still in after the round, each set of teams with the chance of it.
    after: dict[frozenset[int], float] = field(default_factory=dict)

    def play(self, still: frozenset[int], chance: float, pairs: Sequence[Pair]) -> None:
        """Every way the round may end for one set of teams left, each with its chance."""
        paired = {team for pair in pairs for team in pair if team is not None}
        outcomes = [self._outcomes(pair, chance) for pair in pairs]
        for result in itertools.product(*(found for found in outcomes if found)):
            share = chance * math.prod(part for _, part in result)
            for team, _ in result:
                self.winning[team] = self.winning.get(team, 0.0) + share
            key = frozenset((still - paired) | {team for team, _ in result})
            self.after[key] = self.after.get(key, 0.0) + share

    def _outcomes(self, pair: Pair, chance: float) -> list[tuple[int, float]]:
        """Who may win one match, each with the chance of it if the match is played."""
        one, other = pair
        if one is None or other is None:
            # A side with nobody to fill it is a bye: the other team goes through.
            alone = one if one is not None else other
            return [(alone, 1.0)] if alone is not None else []
        for team, against in ((one, other), (other, one)):
            met = self.meets.setdefault(team, {})
            met[against] = met.get(against, 0.0) + chance
        won = self.decided.get(frozenset((one, other)))
        if won is not None:
            return [(won, 1.0)]
        first = self.duel(self.played, one, other)
        return [(one, first), (other, 1.0 - first)]


def reseeded_odds(
    path: Sequence[BracketMatch],
    order: Sequence[int],
    weeks: Mapping[int, tuple[int, ...]],
    duel: Duel,
) -> TitleOdds:
    """The chance each team plays in and wins each round, in a bracket that re-seeds.

    The first round is played as Sleeper draws it, and every round after it pairs the best
    seed left with the worst, the second best with the second worst, and so on. `order` is
    the teams in seed order, the best first. A round Sleeper has filled is played as it
    stands, match by match. A round it has not filled yet goes over every way the round
    before may end, each with its chance, and stands as one entry for the whole round, as
    `MatchOdds.meets` describes. `path` and `weeks` are as `title_odds` takes them.

    It raises ValueError when the bracket's rounds do not fit byes in the first round and
    full rounds after it, or a team in it has no seed.
    """
    seed = {team: index for index, team in enumerate(order)}
    rounds = _rounds(path)
    numbers = sorted(rounds)
    second = rounds[numbers[1]] if len(numbers) > 1 else None
    teams = _playing(rounds[numbers[0]], second, order)
    if not teams <= set(seed):
        msg = "a team in the bracket has no seed"
        raise ValueError(msg)
    left: dict[frozenset[int], float] = {teams: 1.0}
    found: list[MatchOdds] = []
    for number in numbers:
        matches = rounds[number]
        filled = number == numbers[0] or _filled(matches)
        decided = {frozenset(match.teams): match.winner for match in matches if match.winner}
        played = _Round(weeks.get(number, ()), duel, decided)
        for still, chance in left.items():
            pairs: list[Pair] = [(match.team1, match.team2) for match in matches]
            if not filled:
                if 2 * len(matches) != len(still):
                    msg = "a round's matches do not pair the teams left in it"
                    raise ValueError(msg)
                pairs = list(best_against_worst(still, seed))
            played.play(still, chance, pairs)
        left = played.after
        if filled:
            found += [_set_match(match, played.played, played.winning) for match in matches]
        else:
            entry = MatchOdds(matches[0], played.played, ({}, {}), played.winning, played.meets)
            found.append(entry)
    return TitleOdds(tuple(found))


def _set_match(
    match: BracketMatch, played: tuple[int, ...], winning: Mapping[int, float]
) -> MatchOdds:
    """A match whose teams are set, with each team's chance to win it."""
    first = {match.team1: 1.0} if match.team1 is not None else {}
    second = {match.team2: 1.0} if match.team2 is not None else {}
    if match.winner is not None:
        won = {match.winner: 1.0}
    else:
        won = {team: winning.get(team, 0.0) for team in match.teams}
    return MatchOdds(match, played, (first, second), won)


def scored(team_name: str, points: float) -> Side:
    """A team's week once its games are over: Sleeper's points, with nothing left to chance."""
    return Side(team_name, (Entry("", None, Basis.SCORED, points, so_far=points),))


def round_chance(weeks: Sequence[tuple[Side, Side]]) -> float:
    """The chance the first team outscores the second over a round, from each week's teams.

    It is 0 or 1 only once every game is over, so a certain chance means a decided round.
    """
    expected = variance = 0.0
    for first, second in weeks:
        week_gap, week_variance = gap(first, second)
        expected += week_gap
        variance += week_variance
    chance = chance_to_outscore(expected, math.sqrt(variance), 0.0, 0.0)
    if variance > 0:
        return min(max(chance, UNDECIDED), 1.0 - UNDECIDED)
    return chance
