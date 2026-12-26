"""What a replay of past weeks produces: projections and calls, each with its result."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GradedPlayer:
    """One player's projection for a past week, and what he then scored."""

    season: int
    week: int
    player_id: str
    position: str
    team: str
    opponent: str
    # The expected points and the spread around them, as the tool would have shown them.
    projected: float
    spread: float
    # The points he scored.
    actual: float
    # How many past games the projection rested on.
    games: int = 0

    @property
    def miss(self) -> float:
        return self.actual - self.projected

    def same_game(self, other: GradedPlayer) -> bool:
        """Whether the two played in the same game that week, on either side."""
        return self.team in (other.team, other.opponent)


@dataclass(frozen=True)
class WeekReplay:
    """Every player projected for one past week who then played in it."""

    season: int
    week: int
    players: tuple[GradedPlayer, ...]


@dataclass(frozen=True)
class GradedCall:
    """One start/sit call the lineup engine would have made, and whether it was right."""

    season: int
    week: int
    slot: str
    # The starter's position.
    position: str
    # The stated probability that the starter outscores the alternative.
    confidence: float
    # The starter's projected points less the alternative's.
    gap: float
    # The two spreads combined, which is one standard deviation around `gap`.
    spread: float
    # 1 when the starter scored more, 0 when the alternative did, and 0.5 for a tie.
    outcome: float
    # Whether the two players were in the same game.
    same_game: bool = False
    # How far each player's score was from his projection: the starter's, then the
    # alternative's.
    starter_miss: float = 0.0
    other_miss: float = 0.0

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


@dataclass(frozen=True)
class GradedPair:
    """Two players in the same game, such as two who could have met in one start/sit call."""

    season: int
    week: int
    # How far each player's score was from his projection, as a multiple of his spread.
    first: float
    second: float
    # Whether the two were on the same team. They were opponents when not.
    teammates: bool
    # Each player's position: the first's, then the second's.
    positions: tuple[str, str] = ("", "")

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


@dataclass(frozen=True)
class GradedMatchup:
    """One week's game between two made-up teams, each starting the lineup the start/sit
    engine sets, and whether the team the win chance favoured won it.

    It is told from the favourite's side: the team the chance to win puts at 50% or more.
    """

    season: int
    week: int
    # The chance to win the favourite is given, as `sportstools matchups` works it out.
    confidence: float
    # The favourite's projected points less the other team's.
    gap: float
    # One standard deviation around `gap`.
    spread: float
    # 1 when the favourite scored more, 0 when the other team did, and 0.5 for a tie.
    outcome: float

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)
