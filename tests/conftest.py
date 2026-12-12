from collections.abc import Iterator

import pytest

from tests.fakes import FakeSleeper, standard_sleeper


@pytest.fixture(autouse=True, scope="session")
def temporary_default_folders(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Point the cache and data folders into pytest's temporary folder.

    A test that runs a command without naming those folders would otherwise write to the
    real ones, and the web app would show what it kept there (#101). So the settings that
    name them are cleared, in case the shell running the tests exports them, and the
    default folders they fall back to are temporary.
    """
    folders = tmp_path_factory.mktemp("default-folders")
    with pytest.MonkeyPatch.context() as patch:
        for prefix in ("SPORTSTOOLS_", "SPORTS_TOOLS_"):
            for name in ("CACHE_DIR", "DATA_DIR"):
                patch.delenv(f"{prefix}{name}", raising=False)
        patch.delenv("LOCALAPPDATA", raising=False)
        patch.setenv("XDG_CACHE_HOME", str(folders / "cache"))
        patch.setenv("XDG_DATA_HOME", str(folders / "data"))
        yield


@pytest.fixture
def sleeper() -> FakeSleeper:
    """A fake Sleeper with one user in two leagues, and a team in the first of them."""
    return standard_sleeper()
