import json
import logging
from pathlib import Path

import pytest

from sportstools.sleeper.cache import RENAME_WAIT, Cache, FileCache, MemoryCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(params=["memory", "file"])
def cache(request: pytest.FixtureRequest, tmp_path: Path, clock: FakeClock) -> Cache:
    if request.param == "memory":
        return MemoryCache(clock=clock)
    return FileCache(tmp_path / "cache", clock=clock)


def test_returns_what_was_stored(cache: Cache) -> None:
    cache.set("/league/1", {"name": "Synthetic League", "slots": ["QB", "BN"]})

    assert cache.get("/league/1", max_age=60) == {"name": "Synthetic League", "slots": ["QB", "BN"]}


def test_misses_a_key_that_was_never_stored(cache: Cache) -> None:
    assert cache.get("/league/1", max_age=60) is None


def test_misses_a_value_older_than_max_age(cache: Cache, clock: FakeClock) -> None:
    cache.set("/league/1", [1, 2, 3])

    clock.now += 59
    assert cache.get("/league/1", max_age=60) == [1, 2, 3]
    clock.now += 1
    assert cache.get("/league/1", max_age=60) is None


def test_a_new_value_replaces_the_old_one(cache: Cache) -> None:
    cache.set("/state/nfl", {"week": 14})
    cache.set("/state/nfl", {"week": 15})

    assert cache.get("/state/nfl", max_age=60) == {"week": 15}


def test_file_cache_is_shared_between_instances(tmp_path: Path, clock: FakeClock) -> None:
    FileCache(tmp_path, clock=clock).set("/state/nfl", {"week": 15})

    assert FileCache(tmp_path, clock=clock).get("/state/nfl", max_age=60) == {"week": 15}


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[1, 2]",
        '{"key": "/another/key", "stored_at": 1000, "value": 1}',
        '{"key": "/state/nfl", "stored_at": "yesterday", "value": 1}',
    ],
)
def test_file_cache_treats_a_damaged_file_as_a_miss(
    tmp_path: Path, clock: FakeClock, content: str
) -> None:
    cache = FileCache(tmp_path, clock=clock)
    cache.set("/state/nfl", {"week": 15})
    (stored,) = tmp_path.glob("*.json")
    stored.write_text(content, encoding="utf-8")

    assert cache.get("/state/nfl", max_age=60) is None


def test_file_cache_leaves_no_temporary_files(tmp_path: Path, clock: FakeClock) -> None:
    cache = FileCache(tmp_path, clock=clock)

    cache.set("/state/nfl", {"week": 14})
    cache.set("/state/nfl", {"week": 15})

    assert [path.suffix for path in tmp_path.iterdir()] == [".json"]


def test_file_cache_that_cannot_be_written_is_skipped(
    tmp_path: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    # A file where the cache directory should be, so the directory cannot be made.
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    cache = FileCache(blocked, clock=clock)

    with caplog.at_level(logging.WARNING):
        cache.set("/state/nfl", {"week": 15})

    assert cache.get("/state/nfl", max_age=60) is None
    assert "Could not write to the cache" in caplog.text
    assert blocked.read_text(encoding="utf-8") == "not a directory"


def test_file_cache_removes_its_temporary_file_when_the_rename_fails(
    tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Path, target: Path) -> Path:
        raise PermissionError("the target is in use")

    waits: list[float] = []
    cache = FileCache(tmp_path, clock=clock, sleep=waits.append)
    cache.set("/state/nfl", {"week": 14})
    monkeypatch.setattr(Path, "replace", refuse)

    cache.set("/state/nfl", {"week": 15})

    assert [path.suffix for path in tmp_path.iterdir()] == [".json"]
    assert cache.get("/state/nfl", max_age=60) == {"week": 14}
    # It gave up within half a second.
    assert 0.0 < sum(waits) < 0.5


def test_file_cache_waits_for_a_file_another_program_has_open(
    tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    cache = FileCache(tmp_path, clock=clock, sleep=waits.append)
    cache.set("/players/nfl", "old")
    rename = Path.replace

    # As on Windows while another command reads the file: refused until it is closed.
    def busy(path: Path, target: Path) -> Path:
        if len(waits) < 3:
            raise PermissionError("in use")
        return rename(path, target)

    monkeypatch.setattr(Path, "replace", busy)
    cache.set("/players/nfl", "new")

    assert cache.get("/players/nfl", max_age=60) == "new"
    assert waits == [RENAME_WAIT] * 3


def test_an_entry_carries_when_it_was_stored(cache: Cache, clock: FakeClock) -> None:
    cache.set("/players/nfl", {"101": {}})
    stored = clock.now

    clock.now += 30
    assert cache.entry("/players/nfl", max_age=60) == (stored, {"101": {}})
    clock.now += 30
    assert cache.entry("/players/nfl", max_age=60) is None
    assert cache.entry("/state/nfl", max_age=60) is None


def test_stored_at_is_when_a_value_was_stored_however_long_ago(
    cache: Cache, clock: FakeClock
) -> None:
    assert cache.stored_at("/players/nfl") is None

    cache.set("/players/nfl", {"101": {}})
    clock.now += 10 * 86_400

    stored_at = cache.stored_at("/players/nfl")
    assert stored_at == 1_000.0
    assert cache.stored_at("/state/nfl") is None


def test_json_text_is_kept_with_the_time_it_is_given(cache: Cache, clock: FakeClock) -> None:
    cache.set_json("/players/nfl", '{"101": {"team": "KC"}}', 900.0)

    found = cache.entry("/players/nfl", max_age=200)
    assert found == (900.0, {"101": {"team": "KC"}})
    stored_at = cache.stored_at("/players/nfl")
    assert stored_at == 900.0


def test_file_cache_keeps_json_text_as_it_was_given(tmp_path: Path, clock: FakeClock) -> None:
    text = '{\n  "101": {"name": "Synthetic \\u00e9"},\r\n  "102": {}\n}'

    FileCache(tmp_path, clock=clock).set_json("/players/nfl", text, 900.0)

    (stored,) = tmp_path.glob("*.json")
    written = stored.read_bytes().decode()
    assert written == f'{{"key": "/players/nfl", "stored_at": 900.0, "value": {text}}}'


def test_file_cache_writes_an_entry_as_json_dump_writes_it(
    tmp_path: Path, clock: FakeClock
) -> None:
    FileCache(tmp_path, clock=clock).set("/state/nfl", {"week": 15, "name": "Ä"})

    (stored,) = tmp_path.glob("*.json")
    entry = {"key": "/state/nfl", "stored_at": 1_000.0, "value": {"week": 15, "name": "Ä"}}
    assert stored.read_text(encoding="utf-8") == json.dumps(entry)


def test_file_cache_reads_when_a_value_was_stored_from_the_start_of_its_file(
    tmp_path: Path, clock: FakeClock
) -> None:
    cache = FileCache(tmp_path, clock=clock)
    cache.set("/players/nfl", {"101": {"team": "KC"}})
    (stored,) = tmp_path.glob("*.json")
    # Cut short past its start, the file cannot be read whole, but its start still says
    # when the value was stored.
    stored.write_bytes(stored.read_bytes()[:-2])

    assert cache.get("/players/nfl", max_age=60) is None
    stored_at = cache.stored_at("/players/nfl")
    assert stored_at == 1_000.0


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"key": "/another/key", "stored_at": 1000, "value": 1}',
        '{"key": "/state/nfl", "stored_at": "yesterday", "value": 1}',
        '{"key": "/state/nfl", "stored_at": 1.0.0, "value": 1}',
        '{"key": "/state/\\xfl", "stored_at": 1000, "value": 1}',
        '{"value": 1, "key": "/state/nfl", "stored_at": 1000}',
    ],
)
def test_file_cache_says_nothing_was_stored_for_a_damaged_file(
    tmp_path: Path, clock: FakeClock, content: str
) -> None:
    cache = FileCache(tmp_path, clock=clock)
    cache.set("/state/nfl", {"week": 15})
    (stored,) = tmp_path.glob("*.json")
    stored.write_text(content, encoding="utf-8")

    assert cache.stored_at("/state/nfl") is None


def test_file_cache_that_cannot_be_written_skips_json_text(
    tmp_path: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    cache = FileCache(blocked, clock=clock)

    with caplog.at_level(logging.WARNING):
        cache.set_json("/players/nfl", "{}", 900.0)

    assert cache.stored_at("/players/nfl") is None
    assert "Could not write to the cache" in caplog.text
