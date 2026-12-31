"""Settings, read from the environment and from a `.env` file. `.env.example` lists them."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sportstools.projections.sources import DEFAULT_SOURCE

APP_DIR = "sportstools"
LEGACY_APP_DIR = "sports-tools"

# How old the injury statuses may be before the start/sit calls show them as out of date.
STATUS_MAX_AGE = timedelta(hours=24)

# The setting that holds the hash of the web app's password, which `sportstools password`
# writes to `.env`.
PASSWORD_HASH = "SPORTSTOOLS_PASSWORD_HASH"  # noqa: S105 - the setting's name, not a value


@dataclass(frozen=True)
class Settings:
    sleeper_username: str | None
    cache_dir: Path
    # The key for The Odds API. It is a secret, so it is left out of the settings' repr.
    odds_api_key: str | None = field(default=None, repr=False)
    # The promotions the owner has entered. They describe real accounts, so git ignores it.
    promos_file: Path = Path("promos.toml")
    # The owner's bet log and bankroll rules. Both are real, so git ignores them too.
    bets_file: Path = Path("bets.csv")
    bankroll_file: Path = Path("bankroll.toml")
    # The markets confirmed as offered in Pennsylvania, which every bet the tool
    # recommends is checked against. It describes the state, not the owner, so it is
    # committed.
    markets_file: Path = Path("pa-markets.toml")
    # Which projection source the weekly commands and the web service use, by its name
    # in `projections/sources.py`.
    projection_source: str = DEFAULT_SOURCE
    # Where the tool keeps what it stores between runs, such as backtest results. It is
    # outside the repository. None keeps nothing, which is what tests want.
    data_dir: Path | None = None
    # How old the injury statuses may be before the start/sit calls show them as out of date.
    status_max_age: timedelta = STATUS_MAX_AGE
    # A slow hash of the password the web app asks for when the service listens beyond
    # this computer, as `sportstools password` writes it. Never the password itself.
    password_hash: str | None = field(default=None, repr=False)
    # The key the notifications to the owner's devices are signed with, as `sportstools
    # push-key` writes it. It is a secret, so it is left out of the settings' repr.
    push_key: str | None = field(default=None, repr=False)
    # A mailto: or https: address the push services may write to about the notifications.
    # Apple's asks for one.
    push_contact: str | None = None
    # Where the off-server copier says when a copy last went through (`services.py`), as on
    # the server. None where nothing is copied off this computer.
    offsite_file: Path | None = None


def read_env_file(path: Path) -> dict[str, str]:
    """The `NAME=value` lines of a file. A missing file gives no settings."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values = {}
    for raw in lines:
        line = raw.strip().removeprefix("export ")
        name, separator, value = line.partition("=")
        if not separator or line.startswith("#"):
            continue
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def _app_dir(root: Path) -> Path:
    """Use the renamed directory unless only the old one exists."""
    current = root / APP_DIR
    legacy = root / LEGACY_APP_DIR
    return legacy if legacy.exists() and not current.exists() else current


def _setting(environ: Mapping[str, str], file_values: Mapping[str, str], name: str) -> str | None:
    """Read a setting, keeping environment-over-file precedence across the rename."""
    for source in (environ, file_values):
        for prefix in ("SPORTSTOOLS_", "SPORTS_TOOLS_"):
            key = f"{prefix}{name}"
            if key in source:
                return source[key]
    return None


def hours(text: str | None, default: timedelta) -> timedelta:
    """A number of hours above zero, or `default` when it is missing or not such a number."""
    try:
        value = float(text or "")
    except ValueError:
        return default
    return timedelta(hours=value) if math.isfinite(value) and value > 0 else default


def default_cache_dir(environ: Mapping[str, str]) -> Path:
    """The user's cache directory for this tool, which is outside the repository."""
    if local_app_data := environ.get("LOCALAPPDATA"):
        return _app_dir(Path(local_app_data)) / "cache"
    if xdg_cache_home := environ.get("XDG_CACHE_HOME"):
        return _app_dir(Path(xdg_cache_home))
    return _app_dir(Path.home() / ".cache")


def default_data_dir(environ: Mapping[str, str]) -> Path:
    """The user's data directory for this tool, which is outside the repository."""
    if local_app_data := environ.get("LOCALAPPDATA"):
        return _app_dir(Path(local_app_data)) / "data"
    if xdg_data_home := environ.get("XDG_DATA_HOME"):
        return _app_dir(Path(xdg_data_home))
    return _app_dir(Path.home() / ".local" / "share")


def load_settings(
    environ: Mapping[str, str] | None = None, env_file: Path | None = None
) -> Settings:
    """Read the settings. The environment takes precedence over the `.env` file."""
    environ = os.environ if environ is None else environ
    file_values = read_env_file(env_file or Path(".env"))
    values = {**file_values, **environ}
    cache_dir = _setting(environ, file_values, "CACHE_DIR")
    promos_file = _setting(environ, file_values, "PROMOS_FILE")
    bets_file = _setting(environ, file_values, "BETS_FILE")
    bankroll_file = _setting(environ, file_values, "BANKROLL_FILE")
    data_dir = _setting(environ, file_values, "DATA_DIR")
    markets_file = _setting(environ, file_values, "MARKETS_FILE")
    offsite_file = _setting(environ, file_values, "OFFSITE_FILE")
    return Settings(
        sleeper_username=values.get("SLEEPER_USERNAME") or None,
        cache_dir=Path(cache_dir) if cache_dir else default_cache_dir(environ),
        odds_api_key=values.get("ODDS_API_KEY") or None,
        promos_file=Path(promos_file) if promos_file else Path("promos.toml"),
        bets_file=Path(bets_file) if bets_file else Path("bets.csv"),
        bankroll_file=Path(bankroll_file) if bankroll_file else Path("bankroll.toml"),
        markets_file=Path(markets_file) if markets_file else Path("pa-markets.toml"),
        projection_source=(_setting(environ, file_values, "PROJECTIONS") or DEFAULT_SOURCE)
        .strip()
        .lower(),
        data_dir=Path(data_dir) if data_dir else default_data_dir(environ),
        status_max_age=hours(
            _setting(environ, file_values, "STATUS_MAX_AGE_HOURS"), STATUS_MAX_AGE
        ),
        password_hash=values.get(PASSWORD_HASH) or None,
        push_key=_setting(environ, file_values, "PUSH_KEY") or None,
        push_contact=(_setting(environ, file_values, "PUSH_CONTACT") or "").strip() or None,
        offsite_file=Path(offsite_file) if offsite_file else None,
    )
