"""The backtest's results as the web app shows them, and as the store keeps them."""

import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools.backtest.command import Choices, backtest, standard_rules
from sportstools.backtest.page import (
    FROM_APP,
    FROM_COMMAND_LINE,
    BacktestRun,
    latest_run,
    run_page,
    save_run,
)
from sportstools.backtest.report import render_text
from sportstools.config import Settings
from sportstools.store import FILE_NAME, Store
from tests.backtest.builders import season_dataset

NOW = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username=None, cache_dir=tmp_path / "cache", data_dir=tmp_path / "data")


@pytest.fixture(scope="module")
def run() -> BacktestRun:
    settings = Settings(sleeper_username=None, cache_dir=Path("unused"))
    dataset = season_dataset((2024, 2025, 2026))
    report = backtest(
        standard_rules(teams=2), Choices(seasons=[2025, 2026]), settings, dataset, NOW
    )
    # The page words nothing itself: each of its lines is one the command line prints.
    printed = render_text(report)
    page = run_page(report, FROM_COMMAND_LINE)
    for line in [page.title, *page.setup, page.calls_title, *page.scores, *page.notes]:
        assert line in printed
    return page


def test_a_run_is_kept_and_read_back(settings: Settings, run: BacktestRun) -> None:
    assert latest_run(settings) is None

    assert save_run(settings, run) is True

    assert latest_run(settings) == run


def test_the_page_shows_the_last_run_kept(settings: Settings, run: BacktestRun) -> None:
    later = run.model_copy(update={"source": FROM_APP})

    save_run(settings, run)
    save_run(settings, later)

    assert latest_run(settings) == later


def test_settings_with_no_data_directory_keep_nothing(tmp_path: Path, run: BacktestRun) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")

    assert save_run(settings, run) is False
    assert latest_run(settings) is None
    assert list(tmp_path.iterdir()) == []


def test_a_run_that_cannot_be_kept_is_a_warning_and_not_an_error(
    tmp_path: Path, run: BacktestRun, caplog: pytest.LogCaptureFixture
) -> None:
    in_the_way = tmp_path / "data"
    in_the_way.write_text("a file where the folder would go", encoding="utf-8")
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache", data_dir=in_the_way)

    with caplog.at_level(logging.WARNING):
        assert save_run(settings, run) is False

    assert "The backtest was not kept for the web app" in caplog.text
    assert latest_run(settings) is None


def test_a_store_that_cannot_be_read_shows_no_run(
    settings: Settings, run: BacktestRun, caplog: pytest.LogCaptureFixture
) -> None:
    assert settings.data_dir is not None
    save_run(settings, run)
    (settings.data_dir / FILE_NAME).write_text("not a database", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        assert latest_run(settings) is None

    assert "The last backtest kept could not be read (StoreError)" in caplog.text


def test_a_kept_run_an_older_version_wrote_is_left_unshown(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_backtest(NOW, FROM_APP, '{"title": "Half a run"}')

    with caplog.at_level(logging.WARNING):
        assert latest_run(settings) is None

    assert "could not be read (ValidationError)" in caplog.text


def test_the_page_carries_the_matchups_as_the_command_line_prints_them(run: BacktestRun) -> None:
    settings = Settings(sleeper_username=None, cache_dir=Path("unused"))
    report = backtest(
        standard_rules(teams=2),
        Choices(seasons=[2025, 2026]),
        settings,
        season_dataset((2024, 2025, 2026)),
        NOW,
    )
    printed = render_text(report)

    assert run.matchups_title is not None
    assert run.matchups_title.startswith("Chance to win a matchup: ")
    assert run.matchups is not None
    assert run.matchups.rows[-1][0] == "All games"
    assert run.matchups_note is not None
    for line in [run.matchups_title, *run.matchup_scores, run.matchups_note]:
        assert line in printed


def test_a_run_kept_before_matchups_were_graded_still_reads(run: BacktestRun) -> None:
    kept = run.model_dump()
    for field in ("matchups_title", "matchups", "matchup_scores", "matchups_note"):
        del kept[field]

    old = BacktestRun.model_validate(kept)

    assert old.matchups_title is None
    assert old.matchups is None
    assert old.matchup_scores == []
    assert old.matchups_note is None
