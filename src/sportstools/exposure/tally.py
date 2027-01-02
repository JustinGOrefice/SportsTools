"""What rides on each game still to finish this week, across every league and open bet.

A starter rides on his game in each league that starts him: for the owner in his own
lineups, and against him in his opponents'. He counts for the points he still has to score
under that league's scoring, as the chance to win counts them, so the figures are those of
the matchups as they stand. A starter who will not score as he stands, because he is on a
bye, ruled out or without an NFL team, rides on nothing and is left out, as is a game that
is over.

An open bet rides on the game it is on: an NFL game that kicks off on the bet's day and in
which every team the bet's game names plays. A bet on another sport, on more than one game,
such as a parlay over games on different days, or logged without a kickoff cannot be tied
to one game, and is kept apart.

A bet that spans more than one game, such as a parlay with legs in two games, rides on
each of them: every team its game names must play in one of the week's games, and it must
kick off on the day of one of them. It is counted on each game still to finish, whole,
since losing any one leg loses it all, and apart from the bets on that game alone.

A parlay with legs matched to games is placed by its legs instead of its words: each leg by
its own game, kickoff and sport. Its words join the games of every leg, and in another sport
a team can share an NFL team's nickname. It rides on each NFL game of the week that a leg is
on, whatever its other legs are on, and is on one game alone only when every leg is.

A prop logged with its player rides on him as well, when he starts in one of the week's
lineups: his name must match the starter's, and his game must be the bet's. An NFL prop
whose game is in the owner's own words, naming no team, is tied to the game through him,
when it kicks off that day. A prop on a player in none of the week's lineups is listed
under his name as well as on its game, when it is tied to a game still to finish and no
starter of the week has his name.

A suffix such as Jr. counts in a name when the lineups or Sleeper's player list show two players
whom it tells apart, as a father and a son: both in the bet's game, or one there and the other
starting in another, or for a bet in the owner's own words both playing that day. The bet is then
on the one whose name it fits best, and a name that fits both alike is on neither.

A parlay rides on each player one of its matched legs names, by the same rules and in that
leg's own game, and is listed under him once, however many of its legs are on him. Its stake
is on every leg, so it is counted apart from the props on him alone.

Each starter is weighed by how far the chance to win his matchup moves with his score: the
chance when he scores one spread below the points he counts for, and when he scores one
above, as `matchups` works the chance out. In a league that cuts the lowest score each week,
no one team is your opponent, so only your own starters are counted, each weighed by how far
the chance to survive the week's cut moves with his score.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from sportstools.bets.models import Bet
from sportstools.lineup.matchup import GAME_LENGTH, Basis, MatchupOutlook, Side, Swing, swing
from sportstools.lineup.matchup_report import MatchupReport
from sportstools.lineup.survival import SurvivalOutlook, survival_swing
from sportstools.odds.names import name_key, plain_name, same_player
from sportstools.odds.teams import NFL_TEAMS, named_in
from sportstools.odds.the_odds_api import NFL
from sportstools.projections.models import Game, Schedule
from sportstools.projections.outlook import PlayerOutlook
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.models import Player

# The starters who may still score: those projected, those whose game is on, and those with
# no projection, such as a player with no past games, who play all the same.
RIDING = (Basis.PROJECTED, Basis.LIVE, Basis.UNPROJECTED)


@dataclass(frozen=True)
class Stake:
    """A starter in one league's matchup, and what he still has to score there."""

    league: str
    player: PlayerOutlook
    basis: Basis
    # The expected points still to come: all of his projection, or the share of it left in a
    # game that is on. 0 without a projection.
    to_come: float
    # What Sleeper has for him so far, once his game has kicked off.
    so_far: float = 0.0
    # How far the chance to win this matchup moves with his score. None when it does not,
    # as for a starter without a projection.
    swing: Swing | None = None
    # Whether `swing` is in the chance to survive the week's cut, in a league that cuts the
    # lowest score each week, in place of the chance to win.
    survival: bool = False

    @property
    def weight(self) -> float:
        """How far apart the chances to win are as he scores low or high. 0 without a swing."""
        return 0.0 if self.swing is None else self.swing.size


@dataclass(frozen=True)
class Spanning:
    """A bet that spans more than one game, with those of the week it spans, the earliest
    first."""

    bet: Bet
    games: tuple[Game, ...]
    # How many of a parlay's matched legs are on none of the week's NFL games, such as one in
    # another sport.
    elsewhere: int = 0

    @property
    def unmatched(self) -> int:
        """How many legs are still to match, of a parlay with some matched to their games."""
        bet = self.bet
        return bet.leg_count - len(bet.legs) if bet.legs and bet.leg_count is not None else 0


@dataclass(frozen=True)
class GameStakes:
    """What rides on one game: the starters for and against the owner, and his bets on it."""

    game: Game
    # Whether the game has kicked off.
    on: bool
    mine: tuple[Stake, ...] = ()
    theirs: tuple[Stake, ...] = ()
    bets: tuple[Bet, ...] = ()
    # The bets that span this game and others, such as parlays.
    spanning: tuple[Spanning, ...] = ()

    @property
    def mine_to_come(self) -> float:
        return sum(stake.to_come for stake in self.mine)

    @property
    def theirs_to_come(self) -> float:
        return sum(stake.to_come for stake in self.theirs)

    @property
    def staked(self) -> float:
        """The owner's own money on the game. A bonus bet puts none at risk."""
        return sum(bet.cash_staked for bet in self.bets)

    @property
    def to_win(self) -> float:
        return sum(to_win(bet) for bet in self.bets)

    @property
    def spanning_staked(self) -> float:
        """The owner's own money on the bets that span this game and others."""
        return sum(item.bet.cash_staked for item in self.spanning)

    @property
    def spanning_to_win(self) -> float:
        return sum(to_win(item.bet) for item in self.spanning)


@dataclass(frozen=True)
class PlayerStakes:
    """One player who rides in more than one place: the week's lineups, the props on him and
    the parlays with a leg on him."""

    player: PlayerOutlook
    mine: tuple[Stake, ...]
    theirs: tuple[Stake, ...]
    # The open props on him.
    bets: tuple[Bet, ...] = ()
    # The open parlays with a matched leg on him.
    parlays: tuple[Bet, ...] = ()

    @property
    def places(self) -> int:
        return len(self.mine) + len(self.theirs) + len(self.bets) + len(self.parlays)

    @property
    def weight(self) -> float:
        """How far his score moves the chances to win, across every matchup he starts in."""
        return sum(stake.weight for stake in (*self.mine, *self.theirs))

    @property
    def staked(self) -> float:
        """The owner's own money on props on him."""
        return sum(bet.cash_staked for bet in self.bets)

    @property
    def to_win(self) -> float:
        return sum(to_win(bet) for bet in self.bets)

    @property
    def parlays_staked(self) -> float:
        """The owner's own money on the parlays with a leg on him, which is on every leg."""
        return sum(bet.cash_staked for bet in self.parlays)

    @property
    def parlays_to_win(self) -> float:
        return sum(to_win(bet) for bet in self.parlays)


@dataclass(frozen=True)
class Unstarted:
    """A player in none of the week's lineups, with the open props on him in one game and the
    open parlays with a leg on him there."""

    # His name as the first prop or leg on him gives it.
    name: str
    game: Game
    bets: tuple[Bet, ...] = ()
    parlays: tuple[Bet, ...] = ()

    @property
    def staked(self) -> float:
        return sum(bet.cash_staked for bet in self.bets)

    @property
    def to_win(self) -> float:
        return sum(to_win(bet) for bet in self.bets)

    @property
    def parlays_staked(self) -> float:
        """The owner's own money on the parlays with a leg on him, which is on every leg."""
        return sum(bet.cash_staked for bet in self.parlays)

    @property
    def parlays_to_win(self) -> float:
        return sum(to_win(bet) for bet in self.parlays)


@dataclass(frozen=True)
class LeftOut:
    """A league whose matchup is not counted, and why."""

    league: str
    reason: str


@dataclass(frozen=True)
class Exposure:
    season: int
    week: int
    generated: datetime
    # The games still to finish that something rides on, the earliest first.
    games: tuple[GameStakes, ...]
    # The players in two places or more, the most widely held first: lineups, props and
    # parlays with a leg on them.
    players: tuple[PlayerStakes, ...]
    left_out: tuple[LeftOut, ...]
    # Every open bet. None when the bets were not read.
    open_bets: tuple[Bet, ...] | None
    # The note after the report's own: what the source of the projections does not know.
    source_note: str = ""
    # The players in no lineup with props or legs on them, by game, the earliest first.
    unstarted: tuple[Unstarted, ...] = ()
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()

    @property
    def other_bets(self) -> tuple[Bet, ...]:
        """The open bets on no game still to finish this week."""
        placed = {bet.id for game in self.games for bet in game.bets} | {
            item.bet.id for game in self.games for item in game.spanning
        }
        return tuple(bet for bet in self.open_bets or () if bet.id not in placed)


def to_win(bet: Bet) -> float:
    """What a bet would win beyond its stake, with its boost. A bonus bet wins the same."""
    return bet.to_win


def is_over(game: Game, now: datetime) -> bool:
    """Whether a game has ended, by its result or by the time taken to be a game's length."""
    return game.played or (game.kickoff is not None and game.kickoff + GAME_LENGTH <= now)


def _day(moment: datetime) -> date:
    """The day of a kickoff as the owner sees it, in Eastern time."""
    return moment.astimezone(PENNSYLVANIA).date()


def teams_named(text: str) -> set[str]:
    """The NFL teams a bet's game names, by nickname."""
    return {team for team in NFL_TEAMS if named_in(text, team)}


def game_of(bet: Bet, games: Sequence[Game]) -> Game | None:
    """The game a bet is on, among `games`. None when it is on none of them, or on several.

    Every team the bet's game names must play in the one game, so a parlay with a leg in
    another game is on more than one, whatever day that game is. One with legs matched is on
    a game when all its legs are in and on it.
    """
    if not bet.legs:
        return _named_game(bet.event, bet.kickoff, bet.sport, games)
    on = set(_leg_games(bet, games))
    return on.pop() if len(on) == 1 and len(bet.legs) == bet.leg_count else None


def _leg_games(bet: Bet, games: Sequence[Game]) -> list[Game | None]:
    """The game each matched leg of a parlay is on, among `games`, by what the leg itself
    says. None for a leg on none of them, such as one in another sport."""
    return [_named_game(leg.event, leg.kickoff, leg.sport or bet.sport, games) for leg in bet.legs]


def _named_game(
    event: str, kickoff: datetime | None, sport: str, games: Sequence[Game]
) -> Game | None:
    """The game among `games` that kicks off on the day given and in which every NFL team
    that `event` names plays. None when there is not one alone, and in another sport."""
    named = teams_named(event)
    if sport != NFL or kickoff is None or not named:
        return None
    found = [
        game
        for game in games
        if game.kickoff is not None
        and _day(game.kickoff) == _day(kickoff)
        and named <= {game.home, game.away}
    ]
    return found[0] if len(found) == 1 else None


def games_spanned(bet: Bet, games: Sequence[Game]) -> tuple[Game, ...]:
    """The games among `games` that a bet spans, when it spans more than one, else none.

    Each team the bet's game names must play in one of them, and the bet must kick off on
    the day of one of them, which keeps an open bet of another week out. A parlay with legs
    matched spans the games its legs are on. That can be one of `games`, when another leg is
    on none of them or is still to be matched.
    """
    if bet.legs:
        if game_of(bet, games) is not None:
            return ()
        on = {game: None for game in _leg_games(bet, games) if game is not None}
        return tuple(sorted(on, key=_kickoff_order))
    kickoff = bet.kickoff
    named = teams_named(bet.event)
    if bet.sport != NFL or kickoff is None or not named:
        return ()
    spanned: list[Game] = []
    for name in sorted(named):
        playing = [game for game in games if name in (game.home, game.away)]
        if len(playing) != 1:
            return ()
        if playing[0] not in spanned:
            spanned.append(playing[0])
    if len(spanned) <= 1 or not any(_on_day(bet, game) for game in spanned):
        return ()
    return tuple(sorted(spanned, key=_kickoff_order))


def _kickoff_order(game: Game) -> tuple[bool, float]:
    """The earliest kickoff first, and a game without a time yet last."""
    return (game.kickoff is None, game.kickoff.timestamp() if game.kickoff else 0.0)


def _on_day(bet: Bet, game: Game) -> bool:
    return (
        bet.kickoff is not None
        and game.kickoff is not None
        and _day(bet.kickoff) == _day(game.kickoff)
    )


@dataclass(frozen=True)
class Names:
    """Whom the player a bet names can be. The names are as `plain_name` has them."""

    # The starters of the games still to finish by player id, each with his game.
    riding: Mapping[str, tuple[PlayerOutlook, Game]]
    # The name of every starter of the week, whether or not he will score.
    started: set[str]
    # The names of everyone known to be in each game of the week: its starters, and the
    # players Sleeper's list has on its two teams.
    playing: Mapping[Game, set[str]]

    def starter(self, given: str, games: Sequence[Game]) -> tuple[PlayerOutlook, Game] | None:
        """The starter a name is best taken for among the players of `games`, with his game.
        None when it is best taken for another of them, or fits more than one alike."""
        fits = same_player(given, set[str]().union(*(self.playing[game] for game in games)))
        found = [
            (player, his)
            for player, his in self.riding.values()
            if his in games and plain_name(player.name) in fits
        ]
        return found[0] if len(fits) == len(found) == 1 else None

    def in_no_lineup(self, given: str, game: Game) -> str | None:
        """What a player of a game who is in no lineup is listed by, the same however his name
        is written. None when a starter of the week, in any game, is one the name fits best."""
        fits = same_player(given, self.started | self.playing[game])
        if not self.started.isdisjoint(fits):
            return None
        if len(fits) == 1:
            return fits[0]
        # A name that fits two alike stands by itself, and not with the bets on either.
        return plain_name(given) if fits else name_key(given)


def player_of(bet: Bet, names: Names, game: Game | None) -> tuple[PlayerOutlook, Game] | None:
    """The starter a prop is on, with his game. None when it names nobody, or more than one.

    He must play in the bet's game when it has one. An NFL bet whose game names no team is
    in the owner's own words, so his game is the one he plays on the bet's day. Any other
    bet without a game, on another sport or on several games, is on none of his.
    """
    if bet.player is None or bet.sport != NFL or (game is None and teams_named(bet.event)):
        return None
    games = [his for his in names.playing if _on_day(bet, his)] if game is None else [game]
    return names.starter(bet.player, games)


def _riding(
    league: str,
    side: Side,
    moved: Callable[[str], Swing | None] | None,
    *,
    survival: bool = False,
) -> Iterator[Stake]:
    """The starters on one side who may still score, each weighed by how far `moved` says a
    chance moves with his score, by player id: the chance to survive the week's cut where
    `survival` says so, and otherwise the chance to win."""
    for entry in side.entries:
        if entry.player is not None and entry.basis in RIDING:
            to_come = entry.points - entry.so_far
            swung = None if moved is None else moved(entry.player.player_id)
            yield Stake(league, entry.player, entry.basis, to_come, entry.so_far, swung, survival)


def stakes(league: str, side: Side, outlook: MatchupOutlook | None = None) -> Iterator[Stake]:
    """The starters on one side of a matchup who may still score.

    With `outlook`, the matchup the side is in, each is weighed by how far the chance to win
    it moves with his score.
    """
    if outlook is None:
        return _riding(league, side, None)

    def moved(player_id: str) -> Swing | None:
        return swing(outlook.mine, outlook.opponent, player_id, other=outlook.other)

    return _riding(league, side, moved)


def survival_stakes(league: str, outlook: SurvivalOutlook) -> Iterator[Stake]:
    """Your starters who may still score, in a league that cuts the lowest score each week,
    each weighed by how far the chance to survive the week's cut moves with his score."""

    def moved(player_id: str) -> Swing | None:
        return survival_swing(outlook, player_id)

    return _riding(league, outlook.mine, moved, survival=True)


def _by_weight(held: Sequence[Stake]) -> tuple[Stake, ...]:
    """Starters by how far their score moves the chance to win, then by points to come."""
    return tuple(sorted(held, key=lambda stake: (-stake.weight, -stake.to_come)))


def _playing(
    week: Sequence[Game], players: Iterable[PlayerOutlook | Player]
) -> dict[Game, set[str]]:
    """The names of those of `players` who are in each of the week's games, by their teams."""
    games = {team: game for game in week for team in (game.home, game.away)}
    playing: dict[Game, set[str]] = {game: set() for game in week}
    for player in players:
        if player.team in games:
            playing[games[player.team]].add(plain_name(player.name))
    return playing


def _players(
    games: Sequence[GameStakes],
    props: Mapping[str, Sequence[Bet]],
    parlays: Mapping[str, Sequence[Bet]],
) -> tuple[PlayerStakes, ...]:
    mine: dict[str, list[Stake]] = {}
    theirs: dict[str, list[Stake]] = {}
    found: dict[str, PlayerOutlook] = {}
    for game in games:
        for side, held in ((mine, game.mine), (theirs, game.theirs)):
            for stake in held:
                found.setdefault(stake.player.player_id, stake.player)
                side.setdefault(stake.player.player_id, []).append(stake)
    shared = [
        PlayerStakes(
            player,
            tuple(mine.get(key, ())),
            tuple(theirs.get(key, ())),
            tuple(props.get(key, ())),
            tuple(parlays.get(key, ())),
        )
        for key, player in found.items()
    ]
    return tuple(
        sorted(
            (player for player in shared if player.places > 1),
            key=lambda player: (
                -player.places,
                -player.weight,
                -sum(stake.to_come for stake in player.mine),
                player.player.name,
            ),
        )
    )


@dataclass
class _Placed:
    """Where each open bet rides."""

    # The bets on one game alone, and the bets that span it and others, by game.
    on_game: dict[Game, list[Bet]]
    spanning: dict[Game, list[Spanning]]
    # The props on a starter, by his player id.
    props: dict[str, list[Bet]]
    # The parlays with a leg on a starter, by his player id.
    parlays: dict[str, list[Bet]]
    # The players in no lineup with props or legs on them, by what each is listed by there
    # (`Names.in_no_lineup`) and the game.
    unstarted: dict[tuple[str, Game], Unstarted]


def _place_legs(bet: Bet, week: Sequence[Game], placed: _Placed, names: Names) -> None:
    """List a parlay under each player a matched leg is on, by the leg's own game when that is
    still to finish. A second leg on him adds nothing."""
    for leg, game in zip(bet.legs, _leg_games(bet, week), strict=True):
        if leg.player is None or game not in placed.on_game:
            continue
        on_player = names.starter(leg.player, [game])
        if on_player is not None:
            player, _ = on_player
            held = placed.parlays.setdefault(player.player_id, [])
            if bet not in held:
                held.append(bet)
        elif (key := names.in_no_lineup(leg.player, game)) is not None:
            listed = placed.unstarted.get((key, game), Unstarted(leg.player, game))
            if bet not in listed.parlays:
                placed.unstarted[key, game] = replace(listed, parlays=(*listed.parlays, bet))


def _place(
    bets: Sequence[Bet], week: Sequence[Game], to_finish: Sequence[Game], names: Names
) -> _Placed:
    """Where each open bet rides, among the week's games and the games still to finish."""
    placed = _Placed({game: [] for game in to_finish}, {game: [] for game in to_finish}, {}, {}, {})
    for bet in bets:
        game = game_of(bet, week)
        on_player = player_of(bet, names, game)
        if on_player is not None:
            player, game = on_player
            placed.props.setdefault(player.player_id, []).append(bet)
        elif (
            bet.player is not None
            and game in placed.on_game
            and (key := names.in_no_lineup(bet.player, game)) is not None
        ):
            listed = placed.unstarted.get((key, game), Unstarted(bet.player, game))
            placed.unstarted[key, game] = replace(listed, bets=(*listed.bets, bet))
        _place_legs(bet, week, placed, names)
        if game in placed.on_game:
            placed.on_game[game].append(bet)
        elif game is None:
            spanned = Spanning(bet, games_spanned(bet, week), _leg_games(bet, week).count(None))
            for each in spanned.games:
                if each in placed.spanning:
                    placed.spanning[each].append(spanned)
    return placed


def tally(
    report: MatchupReport,
    schedule: Schedule,
    bets: Sequence[Bet] | None,
    players: Iterable[Player] = (),
) -> Exposure:
    """What rides on each game still to finish in the report's week.

    `bets` is the bet log, or None when it is not to be read. `players` is Sleeper's player
    list, which shows when a starter's father or son, known by a suffix, is in his game too.
    """
    now = report.generated
    week = [
        game for game in schedule.games if (game.season, game.week) == (report.season, report.week)
    ]
    to_finish = [game for game in week if not is_over(game, now)]
    mine: dict[Game, list[Stake]] = {game: [] for game in to_finish}
    theirs: dict[Game, list[Stake]] = {game: [] for game in to_finish}
    left_out = []
    # Every starter of the week, whether or not he will score.
    starters: list[PlayerOutlook] = []
    for team in report.teams:
        league = team.entry.league.name
        if team.survival is not None:
            # No one team is your opponent there, so no starter of theirs is against you.
            mine_side = team.survival.mine
            starters += [entry.player for entry in mine_side.entries if entry.player]
            for stake in survival_stakes(league, team.survival):
                game = schedule.game_for(report.season, report.week, stake.player.team)
                if game in mine:
                    mine[game].append(stake)
            continue
        if team.outlook is None:
            left_out.append(LeftOut(league, team.skipped or ""))
            continue
        for held, side in ((mine, team.outlook.mine), (theirs, team.outlook.opponent)):
            starters += [entry.player for entry in side.entries if entry.player]
            for stake in stakes(league, side, team.outlook):
                game = schedule.game_for(report.season, report.week, stake.player.team)
                if game in held:
                    held[game].append(stake)
    open_bets = None if bets is None else tuple(bet for bet in bets if bet.is_open)
    names = Names(
        {
            stake.player.player_id: (stake.player, game)
            for game in to_finish
            for stake in (*mine[game], *theirs[game])
        },
        {plain_name(player.name) for player in starters},
        _playing(week, [*starters, *players]),
    )
    placed = _place(open_bets or (), week, to_finish, names)
    games = [
        GameStakes(
            game,
            game.kickoff is not None and game.kickoff <= now,
            _by_weight(mine[game]),
            _by_weight(theirs[game]),
            tuple(placed.on_game[game]),
            tuple(placed.spanning[game]),
        )
        for game in to_finish
        if mine[game] or theirs[game] or placed.on_game[game] or placed.spanning[game]
    ]
    # A game with no kickoff time yet goes last.
    games.sort(key=lambda item: (item.game.kickoff is None, item.game.kickoff or now))
    order = {item.game: index for index, item in enumerate(games)}
    alone = sorted(
        placed.unstarted.values(),
        key=lambda item: (order[item.game], name_key(item.name)),
    )
    return Exposure(
        report.season,
        report.week,
        now,
        tuple(games),
        _players(games, placed.props, placed.parlays),
        tuple(left_out),
        open_bets,
        report.source_note,
        tuple(alone),
        report.season_notes,
    )
