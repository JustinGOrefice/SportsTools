import itertools
from collections.abc import Iterator

import pytest

from sportstools.lineup import advice
from sportstools.lineup.advice import Move
from sportstools.projections.outlook import PlayerOutlook
from tests.fakes import FakeSleeper, standard_sleeper


@pytest.fixture(autouse=True, scope="session")
def temporary_folders(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Send the cache and data folders into pytest's temporary folder.

    A test that runs a command without naming those folders would otherwise use the real
    ones, and the web app would show what it kept there (#101). These two variables win
    over the older `SPORTS_TOOLS_` names, over a `.env` file and over the default folders,
    so setting them covers every way to the real ones.
    """
    folders = tmp_path_factory.mktemp("folders")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SPORTSTOOLS_CACHE_DIR", str(folders / "cache"))
        patch.setenv("SPORTSTOOLS_DATA_DIR", str(folders / "data"))
        yield


@pytest.fixture
def sleeper() -> FakeSleeper:
    """A fake Sleeper with one user in two leagues, and a team in the first of them."""
    return standard_sleeper()


# Far more moves than the lineups of any test make to fit the players who come in.
MOST_MOVES = 1000


@pytest.fixture
def moves_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail the test once the lineup plan has made `MOST_MOVES` moves.

    A plan whose path of moves never ended made one move after another without end (#309),
    so a test of a lineup that lists a player twice fails this way instead of running on
    and stalling the suite, should the plan ever loop again.
    """
    made = itertools.count(1)

    def counted(player: PlayerOutlook, from_slot: str, to_slot: str) -> Move:
        if next(made) > MOST_MOVES:
            pytest.fail(f"The lineup plan made more than {MOST_MOVES} moves: it never ends.")
        return Move(player, from_slot, to_slot)

    monkeypatch.setattr(advice, "Move", counted)
