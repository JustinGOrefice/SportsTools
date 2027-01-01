import os
import stat
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sportstools.api import command
from sportstools.api.command import (
    BEHIND_PROXY,
    ON_NETWORK,
    PROXY_SERVES_HTTPS,
    allowed_hosts,
    is_local,
    with_setting,
)
from sportstools.api.connections import Connection
from sportstools.api.login import (
    LEAST_COST,
    NOT_LOGGED_IN,
    NOT_LOGGED_IN_ON_SERVER,
    hash_password,
    parse_hash,
)
from sportstools.cli import main
from sportstools.config import PASSWORD_HASH, Settings
from tests.api.builders import FROM_APP, PASSWORD, log_in
from tests.api.builders import PASSWORD_HASH as MADE_UP_HASH

# What every test on a network passes: https, with a made-up certificate the run never reads.
OVER_HTTPS = ["--tls-cert", "made-up.pem", "--tls-key", "made-up-key.pem"]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[FastAPI, dict[str, Any]]]:
    """What the serve command would have run, in place of a server that never returns."""
    runs: list[tuple[FastAPI, dict[str, Any]]] = []

    def run(app: FastAPI, **options: Any) -> None:
        runs.append((app, options))

    monkeypatch.setattr(uvicorn, "run", run)
    return runs


def test_serve_listens_on_this_machine_only(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    web_dir = tmp_path / "dist"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<!doctype html><title>Made-up app</title>")

    assert main(["serve", "--web-dir", str(web_dir)], settings=settings) == 0

    app, options = served[0]
    assert options == {
        "host": "127.0.0.1",
        "port": 8000,
        "ssl_certfile": None,
        "ssl_keyfile": None,
        "http": Connection,
    }
    assert capsys.readouterr().out == ""
    assert "Made-up app" in TestClient(app, base_url="http://127.0.0.1:8000").get("/").text
    assert TestClient(app, base_url="http://leagues.example").get("/").status_code == 400


def test_serve_without_a_built_web_app_says_how_to_build_it(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["serve", "--web-dir", str(tmp_path / "dist"), "--port", "8123"], settings=settings)

    assert code == 0
    assert (served[0][1]["host"], served[0][1]["port"]) == ("127.0.0.1", 8123)
    out = capsys.readouterr().out
    assert "has not been built" in out
    assert "npm --prefix web ci && npm --prefix web run build" in out


def test_serve_on_a_network_asks_for_the_password(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # No bet log of the owner's is in reach: the default file names resolve in here.
    monkeypatch.chdir(tmp_path)
    settings = replace(settings, password_hash=MADE_UP_HASH)

    code = main(["serve", "--host", "0.0.0.0", *OVER_HTTPS], settings=settings)  # noqa: S104 - the case under test

    assert code == 0
    app, options = served[0]
    assert options["host"] == "0.0.0.0"  # noqa: S104 - the case under test
    assert capsys.readouterr().out.startswith(ON_NETWORK.format(days=30) + "\n")
    # It is reached by whatever name the network gives the machine.
    client = TestClient(app, base_url="https://192.0.2.10:8443")
    response = client.get("/api/bets")
    assert (response.status_code, response.json()) == (401, {"detail": NOT_LOGGED_IN})
    assert log_in(client).is_success
    assert client.get("/api/bets").is_success


def test_serve_on_a_network_needs_https(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = replace(settings, password_hash=MADE_UP_HASH)

    assert main(["serve", "--host", "192.0.2.10"], settings=settings) == 2

    assert served == []
    err = capsys.readouterr().err
    assert err.startswith("error: with --host 192.0.2.10 other devices can reach the service")
    assert "Pass --tls-cert and --tls-key to serve over https" in err


def test_serve_on_a_network_needs_a_password(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", "--host", "192.0.2.10", *OVER_HTTPS], settings=settings) == 2

    assert served == []
    assert "Set one with `uv run sportstools password`" in capsys.readouterr().err


def test_serve_on_a_network_refuses_a_hash_it_cannot_read(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = replace(settings, password_hash="hunter2")  # noqa: S106 - not a hash, on purpose

    assert main(["serve", "--host", "192.0.2.10", *OVER_HTTPS], settings=settings) == 2

    assert served == []
    assert capsys.readouterr().err == (
        "error: SPORTSTOOLS_PASSWORD_HASH is not a hash `sportstools password` wrote. "
        "Run `sportstools password` to set the password again.\n"
    )


def test_serve_on_this_machine_asks_for_no_password(
    settings: Settings, served: list[tuple[FastAPI, dict[str, Any]]]
) -> None:
    # A password set changes nothing on this machine.
    settings = replace(settings, password_hash=MADE_UP_HASH)

    assert main(["serve"], settings=settings) == 0

    client = TestClient(served[0][0], base_url="http://127.0.0.1:8000")
    assert client.get("/api/settings").json()["login_required"] is False
    assert client.post("/api/login", json={"password": PASSWORD}, headers=FROM_APP).status_code == (
        404
    )


def test_serve_over_https_takes_a_certificate_and_its_key(
    settings: Settings, served: list[tuple[FastAPI, dict[str, Any]]], tmp_path: Path
) -> None:
    cert, key = tmp_path / "made-up.pem", tmp_path / "made-up-key.pem"

    assert main(["serve", "--tls-cert", str(cert), "--tls-key", str(key)], settings=settings) == 0

    options = served[0][1]
    assert (options["ssl_certfile"], options["ssl_keyfile"]) == (cert, key)


def test_serve_behind_a_proxy_takes_what_it_forwards_and_asks_for_the_password(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = replace(settings, password_hash=MADE_UP_HASH)

    code = main(["serve", "--host", "0.0.0.0", "--behind-proxy"], settings=settings)  # noqa: S104 - the case under test

    assert code == 0
    app, options = served[0]
    # No https of its own: the proxy serves it, and forwards the device's address and scheme.
    assert options == {
        "host": "0.0.0.0",  # noqa: S104 - the case under test
        "port": 8000,
        "ssl_certfile": None,
        "ssl_keyfile": None,
        "http": Connection,
        "proxy_headers": True,
        "forwarded_allow_ips": "*",
    }
    assert capsys.readouterr().out.startswith(BEHIND_PROXY.format(days=30) + "\n")
    # Reached by the name the proxy is reached by.
    client = TestClient(app, base_url="https://leagues.example")
    response = client.get("/api/bets")
    assert (response.status_code, response.json()) == (401, {"detail": NOT_LOGGED_IN_ON_SERVER})
    assert log_in(client).is_success
    assert client.get("/api/bets").is_success


def test_serve_behind_a_proxy_on_this_machine_still_asks_for_the_password(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A proxy on this machine reaches 127.0.0.1 for every device that reaches the proxy.
    monkeypatch.chdir(tmp_path)
    settings = replace(settings, password_hash=MADE_UP_HASH)

    assert main(["serve", "--behind-proxy"], settings=settings) == 0

    client = TestClient(served[0][0], base_url="https://leagues.example")
    assert client.get("/api/bets").status_code == 401
    assert log_in(client).is_success


def test_serve_behind_a_proxy_needs_a_password(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", "--behind-proxy"], settings=settings) == 2

    assert served == []
    assert "Set one with `uv run sportstools password`" in capsys.readouterr().err


def test_serve_behind_a_proxy_takes_no_certificate_of_its_own(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = replace(settings, password_hash=MADE_UP_HASH)

    assert main(["serve", "--behind-proxy", *OVER_HTTPS], settings=settings) == 2

    assert served == []
    assert capsys.readouterr().err == PROXY_SERVES_HTTPS + "\n"


@pytest.mark.parametrize("flag", ["--tls-cert", "--tls-key"])
def test_serve_needs_the_certificate_and_the_key_together(
    flag: str,
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", flag, "made-up.pem"], settings=settings) == 2

    assert served == []
    assert capsys.readouterr().err == (
        "error: --tls-cert and --tls-key go together. Pass both or neither.\n"
    )


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),  # noqa: S104 - the case under test
        ("192.0.2.10", False),
        ("battlestation.example", False),
    ],
)
def test_which_addresses_stay_on_this_machine(host: str, local: bool) -> None:
    assert is_local(host) is local
    assert allowed_hosts(host) == (["localhost", "127.0.0.1", "[::1]"] if local else ["*"])


# The password command


@pytest.fixture
def typed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """What the owner types at each prompt, which the test fills in. It runs in a folder of
    the test's own, with a hash cheap to make."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(PASSWORD_HASH, raising=False)
    answers: list[str] = []
    monkeypatch.setattr(command.getpass, "getpass", lambda _prompt: answers.pop(0))
    monkeypatch.setattr(
        command, "hash_password", lambda password: hash_password(password, cost=LEAST_COST)
    )
    return answers


def test_password_keeps_only_a_hash_in_the_env_file(
    settings: Settings, typed: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    typed.extend([PASSWORD, PASSWORD])

    assert main(["password"], settings=settings) == 0

    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert PASSWORD not in text
    name, _, value = text.strip().partition("=")
    assert name == PASSWORD_HASH
    assert parse_hash(value).matches(PASSWORD)
    out = capsys.readouterr()
    assert out.out.startswith("Saved a hash of the password in .env, not the password itself.")
    assert PASSWORD not in out.out + out.err


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps no such permission bits")
def test_a_new_env_file_is_for_its_owner_alone(
    settings: Settings, typed: list[str], tmp_path: Path
) -> None:
    typed.extend([PASSWORD, PASSWORD])

    assert main(["password"], settings=settings) == 0

    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_password_keeps_the_other_settings_and_replaces_the_old_hash(
    settings: Settings, typed: list[str], tmp_path: Path
) -> None:
    env = tmp_path / ".env"
    env.write_bytes(
        b"# Made-up settings\r\nSLEEPER_USERNAME=test_manager\r\n"
        b"SPORTSTOOLS_PASSWORD_HASH=old\r\nODDS_API_KEY=made-up-key\r\n"
        b"export SPORTSTOOLS_PASSWORD_HASH=older"
    )
    typed.extend([PASSWORD, PASSWORD])

    assert main(["password"], settings=settings) == 0

    lines = env.read_bytes().split(b"\r\n")
    assert lines[:2] == [b"# Made-up settings", b"SLEEPER_USERNAME=test_manager"]
    assert lines[2].startswith(b"SPORTSTOOLS_PASSWORD_HASH=scrypt:")
    assert lines[3:] == [b"ODDS_API_KEY=made-up-key", b""]


def test_password_must_be_typed_the_same_twice(
    settings: Settings, typed: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    typed.extend([PASSWORD, PASSWORD + "!"])

    assert main(["password"], settings=settings) == 2

    assert not (tmp_path / ".env").exists()
    assert capsys.readouterr().err == (
        "error: the two passwords did not match. Nothing was changed.\n"
    )


@pytest.mark.parametrize("password", ["short", "x" * 1025])
def test_password_must_be_long_enough_and_not_too_long(
    password: str,
    settings: Settings,
    typed: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    typed.append(password)

    assert main(["password"], settings=settings) == 2

    assert not (tmp_path / ".env").exists()
    assert capsys.readouterr().err == (
        "error: a password takes 12 to 1024 characters. Nothing was changed.\n"
    )


def test_password_warns_when_the_environment_would_hide_it(
    settings: Settings,
    typed: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(PASSWORD_HASH, "set-elsewhere")
    typed.extend([PASSWORD, PASSWORD])

    assert main(["password"], settings=settings) == 0

    assert capsys.readouterr().err.startswith(
        "warning: SPORTSTOOLS_PASSWORD_HASH is also set in the environment"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "NAME=new\n"),
        ("OTHER=1", "OTHER=1\nNAME=new\n"),
        ("OTHER=1\n", "OTHER=1\nNAME=new\n"),
        ("# NAME=commented\nNAME=old\n", "# NAME=commented\nNAME=new\n"),
        ("NAME=old", "NAME=new\n"),
        ("NAMED=other\n", "NAMED=other\nNAME=new\n"),
    ],
)
def test_a_setting_is_set_in_an_env_file(text: str, expected: str) -> None:
    assert with_setting(text, "NAME", "new") == expected
