from collections.abc import Iterator

import pytest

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
