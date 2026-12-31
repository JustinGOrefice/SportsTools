import os
from datetime import timedelta
from pathlib import Path

import pytest

from sportstools.config import (
    Settings,
    default_cache_dir,
    default_data_dir,
    load_settings,
    read_env_file,
)


def test_read_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# a comment",
                "",
                "SLEEPER_USERNAME=test_manager",
                'QUOTED="two words"',
                "SINGLE='single quoted'",
                "export EXPORTED = spaced ",
                "EMPTY=",
                "# COMMENTED=out",
                "not a setting",
            ]
        ),
        encoding="utf-8",
    )

    assert read_env_file(env_file) == {
        "SLEEPER_USERNAME": "test_manager",
        "QUOTED": "two words",
        "SINGLE": "single quoted",
        "EXPORTED": "spaced",
        "EMPTY": "",
    }


def test_a_missing_env_file_gives_no_settings(tmp_path: Path) -> None:
    assert read_env_file(tmp_path / "absent.env") == {}


def test_settings_come_from_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"SLEEPER_USERNAME=from_file\nSPORTSTOOLS_CACHE_DIR={tmp_path / 'cache'}\n",
        encoding="utf-8",
    )

    settings = load_settings({}, env_file)

    assert settings.sleeper_username == "from_file"
    assert settings.cache_dir == tmp_path / "cache"


def test_legacy_setting_names_still_work(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "SPORTS_TOOLS_CACHE_DIR": str(tmp_path / "cache"),
            "SPORTS_TOOLS_BETS_FILE": str(tmp_path / "log.csv"),
            "SPORTS_TOOLS_BANKROLL_FILE": str(tmp_path / "rules.toml"),
            "SPORTS_TOOLS_PROJECTIONS": "baseline",
        },
        tmp_path / "absent.env",
    )

    assert settings.cache_dir == tmp_path / "cache"
    assert settings.bets_file == tmp_path / "log.csv"
    assert settings.bankroll_file == tmp_path / "rules.toml"
    assert settings.projection_source == "baseline"


def test_current_setting_names_take_precedence_over_legacy_names(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "SPORTS_TOOLS_BETS_FILE": str(tmp_path / "old.csv"),
            "SPORTSTOOLS_BETS_FILE": str(tmp_path / "new.csv"),
        },
        tmp_path / "absent.env",
    )

    assert settings.bets_file == tmp_path / "new.csv"


def test_environment_legacy_name_takes_precedence_over_file_current_name(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"SPORTSTOOLS_BETS_FILE={tmp_path / 'new.csv'}\n", encoding="utf-8")

    settings = load_settings(
        {"SPORTS_TOOLS_BETS_FILE": str(tmp_path / "old.csv")},
        env_file,
    )

    assert settings.bets_file == tmp_path / "old.csv"


def test_the_environment_takes_precedence_over_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SLEEPER_USERNAME=from_file\n", encoding="utf-8")

    settings = load_settings({"SLEEPER_USERNAME": "from_environment"}, env_file)

    assert settings.sleeper_username == "from_environment"


def test_an_empty_username_counts_as_unset(tmp_path: Path) -> None:
    assert load_settings({"SLEEPER_USERNAME": ""}, tmp_path / "absent.env").sleeper_username is None


def test_settings_default_to_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLEEPER_USERNAME", "from_process")
    monkeypatch.setenv("SPORTSTOOLS_CACHE_DIR", str(tmp_path / "cache"))

    settings = load_settings()

    assert settings.sleeper_username == "from_process"
    assert settings.cache_dir == tmp_path / "cache"


def test_default_cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

    assert default_cache_dir({"LOCALAPPDATA": str(tmp_path / "local")}) == (
        tmp_path / "local" / "sportstools" / "cache"
    )
    assert default_cache_dir({"XDG_CACHE_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg" / "sportstools"
    )
    assert default_cache_dir({}) == tmp_path / "home" / ".cache" / "sportstools"


def test_default_cache_dir_reuses_only_legacy_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    legacy = tmp_path / "home" / ".cache" / "sports-tools"
    legacy.mkdir(parents=True)

    assert default_cache_dir({}) == legacy


def test_default_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

    assert default_data_dir({"LOCALAPPDATA": str(tmp_path / "local")}) == (
        tmp_path / "local" / "sportstools" / "data"
    )
    assert default_data_dir({"XDG_DATA_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg" / "sportstools"
    )
    assert default_data_dir({}) == tmp_path / "home" / ".local" / "share" / "sportstools"


def test_default_data_dir_reuses_only_legacy_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    legacy = tmp_path / "home" / ".local" / "share" / "sports-tools"
    legacy.mkdir(parents=True)

    assert default_data_dir({}) == legacy


def test_the_tests_never_use_the_real_cache_or_data_folder(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    # tests/conftest.py sends both into pytest's temporary folder for the whole run (#101),
    # even when a `.env` file names other folders.
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"SPORTSTOOLS_CACHE_DIR={tmp_path / 'cache'}\nSPORTSTOOLS_DATA_DIR={tmp_path / 'data'}\n",
        encoding="utf-8",
    )
    temporary = tmp_path_factory.getbasetemp()

    settings = load_settings(os.environ, env_file)

    assert settings.cache_dir.is_relative_to(temporary)
    assert settings.cache_dir != tmp_path / "cache"
    assert settings.data_dir is not None
    assert settings.data_dir.is_relative_to(temporary)
    assert settings.data_dir != tmp_path / "data"


def test_the_data_directory_is_outside_the_repository_unless_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    absent = tmp_path / "absent.env"

    assert load_settings({}, absent).data_dir == (
        tmp_path / "home" / ".local" / "share" / "sportstools"
    )
    assert load_settings({"SPORTSTOOLS_DATA_DIR": str(tmp_path / "kept")}, absent).data_dir == (
        tmp_path / "kept"
    )


def test_the_odds_api_key_is_read_and_kept_out_of_the_repr(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ODDS_API_KEY=synthetic-key\n", encoding="utf-8")

    settings = load_settings({}, env_file)

    assert settings.odds_api_key == "synthetic-key"
    assert "synthetic-key" not in repr(settings)


def test_the_password_hash_is_read_and_kept_out_of_the_repr(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SPORTSTOOLS_PASSWORD_HASH=scrypt:made-up\n", encoding="utf-8")

    settings = load_settings({}, env_file)

    assert settings.password_hash == "scrypt:made-up"  # noqa: S105 - made up for the test
    assert "made-up" not in repr(settings)
    assert load_settings({}, tmp_path / "absent.env").password_hash is None
    assert load_settings({"SPORTSTOOLS_PASSWORD_HASH": ""}, env_file).password_hash is None


def test_the_push_key_is_read_and_kept_out_of_the_repr(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "SPORTSTOOLS_PUSH_KEY=made-up-push-key\nSPORTSTOOLS_PUSH_CONTACT= mailto:a@example.com \n",
        encoding="utf-8",
    )

    settings = load_settings({}, env_file)

    assert settings.push_key == "made-up-push-key"
    assert "made-up-push-key" not in repr(settings)
    assert settings.push_contact == "mailto:a@example.com"
    absent = load_settings({}, tmp_path / "absent.env")
    assert (absent.push_key, absent.push_contact) == (None, None)
    emptied = load_settings({"SPORTSTOOLS_PUSH_KEY": "", "SPORTSTOOLS_PUSH_CONTACT": " "}, env_file)
    assert (emptied.push_key, emptied.push_contact) == (None, None)


def test_the_odds_api_key_is_optional(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path / "absent.env").odds_api_key is None
    assert load_settings({"ODDS_API_KEY": ""}, tmp_path / "absent.env").odds_api_key is None


def test_the_promotions_file_defaults_to_the_working_directory(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path / ".env").promos_file == Path("promos.toml")


def test_the_promotions_file_can_be_moved(tmp_path: Path) -> None:
    settings = load_settings({"SPORTSTOOLS_PROMOS_FILE": str(tmp_path / "mine.toml")}, tmp_path)

    assert settings.promos_file == tmp_path / "mine.toml"


def test_the_bet_log_and_the_bankroll_rules_default_to_the_working_directory(
    tmp_path: Path,
) -> None:
    settings = load_settings({}, tmp_path / ".env")

    assert settings.bets_file == Path("bets.csv")
    assert settings.bankroll_file == Path("bankroll.toml")


def test_the_bet_log_and_the_bankroll_rules_can_be_moved(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "SPORTSTOOLS_BETS_FILE": str(tmp_path / "log.csv"),
            "SPORTSTOOLS_BANKROLL_FILE": str(tmp_path / "rules.toml"),
        },
        tmp_path / ".env",
    )

    assert settings.bets_file == tmp_path / "log.csv"
    assert settings.bankroll_file == tmp_path / "rules.toml"


def test_the_off_server_copier_s_file_is_known_only_when_set(tmp_path: Path) -> None:
    kept = tmp_path / "offsite" / "last-copy"

    unset = load_settings({}, tmp_path / ".env")
    empty = load_settings({"SPORTSTOOLS_OFFSITE_FILE": ""}, tmp_path / ".env")
    moved = load_settings({"SPORTSTOOLS_OFFSITE_FILE": str(kept)}, tmp_path / ".env")

    assert unset.offsite_file is None
    assert empty.offsite_file is None
    assert moved.offsite_file == kept


def test_the_pennsylvania_markets_list_is_the_one_in_the_working_directory_unless_set(
    tmp_path: Path,
) -> None:
    assert load_settings({}, tmp_path / ".env").markets_file == Path("pa-markets.toml")

    moved = load_settings({"SPORTSTOOLS_MARKETS_FILE": str(tmp_path / "pa.toml")}, tmp_path)

    assert moved.markets_file == tmp_path / "pa.toml"


def test_the_projection_source_is_the_usage_model_unless_set(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SPORTSTOOLS_PROJECTIONS= Baseline \n", encoding="utf-8")

    assert load_settings({}, tmp_path / "absent.env").projection_source == "model"
    assert load_settings({"SPORTSTOOLS_PROJECTIONS": ""}, env_file).projection_source == "model"
    assert Settings(None, tmp_path).projection_source == "model"
    # The name is read whatever its case, and checked where it is used.
    assert load_settings({}, env_file).projection_source == "baseline"
    assert load_settings({"SPORTSTOOLS_PROJECTIONS": "magic"}, env_file).projection_source == (
        "magic"
    )


def test_the_status_limit_defaults_to_a_day(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path / ".env").status_max_age == timedelta(hours=24)


@pytest.mark.parametrize(
    ("value", "hours"),
    [("6", 6.0), ("1.5", 1.5), ("0", 24.0), ("-3", 24.0), ("soon", 24.0), ("inf", 24.0)],
)
def test_the_status_limit_can_be_set_in_hours(tmp_path: Path, value: str, hours: float) -> None:
    settings = load_settings({"SPORTSTOOLS_STATUS_MAX_AGE_HOURS": value}, tmp_path / ".env")

    assert settings.status_max_age == timedelta(hours=hours)
