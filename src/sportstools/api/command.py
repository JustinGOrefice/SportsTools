"""The serve command, which runs the web service on this machine, and the password command,
which sets the password the service asks for when it listens beyond it."""

import argparse
import getpass
import ipaddress
import os
import sys
from pathlib import Path
from typing import Any

import uvicorn

from sportstools.api.app import LOCAL_HOSTS, create_app
from sportstools.api.connections import Connection
from sportstools.api.engine import Engine
from sportstools.api.login import (
    FEWEST_CHARACTERS,
    MOST_CHARACTERS,
    SESSION_LENGTH,
    Login,
    LoginError,
    hash_password,
    parse_hash,
)
from sportstools.config import PASSWORD_HASH, Settings
from sportstools.store import open_store

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

# Where `npm run build` leaves the web app, from the top of the repository.
DEFAULT_WEB_DIR = Path("web/dist")

# The file the settings are read from, which `sportstools password` writes the hash to.
ENV_FILE = Path(".env")

NEEDS_HTTPS = (
    "error: with --host {host} other devices can reach the service, and the password it "
    "asks for must not cross the network in the clear. Pass --tls-cert and --tls-key to "
    "serve over https; see the Web App guide's On a phone section."
)

NO_LOGIN_SET = (
    "error: with --host {host} other devices can reach the service, so it asks for a "
    "password, and none is set. Set one with `uv run sportstools password`, then start the "
    "service again."
)

ON_NETWORK = (
    "The service is on your network. Every page asks for the password set with "
    "`sportstools password`, and a login lasts {days} days on each device."
)

BEHIND_PROXY = (
    "The service answers the proxy in front of it, which serves https. Every page asks for "
    "the password set with `sportstools password`, and a login lasts {days} days on each "
    "device."
)

PROXY_SERVES_HTTPS = (
    "error: with --behind-proxy the proxy serves https, so the service takes no certificate "
    "of its own. Pass --behind-proxy or --tls-cert and --tls-key, not both."
)

SAVED = (
    "Saved a hash of the password in {file}, not the password itself. Start the service "
    "again for it to take effect. A device logged in with an earlier password will need to "
    "log in again."
)

SHADOWED = (
    "warning: {name} is also set in the environment, which comes before {file}, so the "
    "service will keep using that one. Remove it from the environment."
)


def add_serve_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    serve = commands.add_parser(
        "serve",
        help="run the web app on this machine, at http://127.0.0.1:8000 unless told otherwise",
    )
    serve.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="the address to listen on (default: %(default)s, which only this machine can "
        "reach). Any other address needs https (--tls-cert and --tls-key) and a password "
        "(`sportstools password`), which every page then asks for",
    )
    serve.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="the port to listen on (default: %(default)s)",
    )
    serve.add_argument(
        "--web-dir",
        type=Path,
        default=DEFAULT_WEB_DIR,
        metavar="DIR",
        help="the built web app (default: %(default)s, which `npm --prefix web run build` "
        "writes). Without it the service still answers under /api",
    )
    serve.add_argument(
        "--tls-cert",
        type=Path,
        metavar="FILE",
        help="serve over https with this certificate, which --tls-key must go with. A "
        "phone installs the app to its home screen only over https",
    )
    serve.add_argument("--tls-key", type=Path, metavar="FILE", help="the private key of --tls-cert")
    serve.add_argument(
        "--behind-proxy",
        action="store_true",
        help="the service is reached only through a reverse proxy that serves https, such as "
        "Caddy on a server: it listens without https of its own, takes the address and scheme "
        "the proxy forwards, and asks for a password (`sportstools password`) on any --host. "
        "Only the proxy may be able to reach its port",
    )


def add_password_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    commands.add_parser(
        "password",
        help="set the password the web app asks for when the service listens beyond this "
        f"computer. It asks for it twice and keeps only a slow hash of it, in {ENV_FILE}",
    )


def is_local(host: str) -> bool:
    """Whether an address to listen on can only be reached from this machine."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def allowed_hosts(host: str) -> list[str]:
    """The host names requests may ask for when the service listens on `host`.

    On this machine alone, only its local names. On any other address the service is
    reached by names it cannot know in advance, so every name is allowed.
    """
    return list(LOCAL_HOSTS) if is_local(host) else ["*"]


def network_login(args: argparse.Namespace, settings: Settings) -> Login | str:
    """The login a service on a network or behind a proxy asks for, or the error that keeps it
    from starting."""
    if args.tls_cert is None and not args.behind_proxy:
        return NEEDS_HTTPS.format(host=args.host)
    if settings.password_hash is None:
        return NO_LOGIN_SET.format(host=args.host)
    try:
        password = parse_hash(settings.password_hash)
    except LoginError as error:
        return f"error: {error}"
    return Login(password, open_store(settings), behind_proxy=args.behind_proxy)


def run_serve(args: argparse.Namespace, settings: Settings) -> int:
    """Run the service until it is stopped."""
    if (args.tls_cert is None) != (args.tls_key is None):
        print("error: --tls-cert and --tls-key go together. Pass both or neither.", file=sys.stderr)
        return 2
    if args.behind_proxy and args.tls_cert is not None:
        print(PROXY_SERVES_HTTPS, file=sys.stderr)
        return 2
    login = None
    # Behind a proxy every request comes from the proxy, which may be on this machine, so
    # the password is asked for on any address.
    if args.behind_proxy or not is_local(args.host):
        found = network_login(args, settings)
        if isinstance(found, str):
            print(found, file=sys.stderr)
            return 2
        login = found
        said = BEHIND_PROXY if args.behind_proxy else ON_NETWORK
        print(said.format(days=SESSION_LENGTH.days))
    if not (args.web_dir / "index.html").is_file():
        print(
            f"The web app has not been built in {args.web_dir}, so only /api will answer. "
            "Build it with: npm --prefix web ci && npm --prefix web run build"
        )
    app = create_app(
        Engine(settings),
        web_dir=args.web_dir,
        allowed_hosts=["*"] if args.behind_proxy else allowed_hosts(args.host),
        login=login,
    )
    options: dict[str, Any] = {}
    if args.behind_proxy:
        # Every request comes from the proxy, the one thing that can reach the port, so the
        # address and scheme it forwards are the device's own.
        options = {"proxy_headers": True, "forwarded_allow_ips": "*"}
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        ssl_certfile=args.tls_cert,
        ssl_keyfile=args.tls_key,
        http=Connection,
        **options,
    )
    return 0


def with_setting(text: str, name: str, value: str) -> str:
    """An env file's text with `name` set to `value`, every other line as it was.

    The first line that sets it is replaced and any later one dropped. Without one, the
    setting goes at the end.
    """
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    placed = False
    for line in lines:
        setting = line.strip().removeprefix("export ").partition("=")[0].strip()
        if setting != name:
            kept.append(line)
        elif not placed:
            ending = line[len(line.rstrip("\r\n")) :] or "\n"
            kept.append(f"{name}={value}{ending}")
            placed = True
    if not placed:
        if kept and not kept[-1].endswith("\n"):
            kept[-1] += "\n"
        kept.append(f"{name}={value}\n")
    return "".join(kept)


def write_env(path: Path, name: str, value: str) -> None:
    """Set one setting in an env file, which only its owner may read when it is new."""
    # As bytes, so the line endings stay as they are.
    text = path.read_bytes().decode("utf-8") if path.exists() else ""
    # Binary, so Windows writes the line endings as they are.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as file:
        file.write(with_setting(text, name, value))


def run_password(_args: argparse.Namespace, _settings: Settings) -> int:
    """Ask for a new password twice, and keep its hash in the env file."""
    fewest, most = FEWEST_CHARACTERS, MOST_CHARACTERS
    password = getpass.getpass(f"New password ({fewest} characters or more): ")
    if not fewest <= len(password) <= most:
        print(
            f"error: a password takes {fewest} to {most} characters. Nothing was changed.",
            file=sys.stderr,
        )
        return 2
    if getpass.getpass("The same password again: ") != password:
        print("error: the two passwords did not match. Nothing was changed.", file=sys.stderr)
        return 2
    write_env(ENV_FILE, PASSWORD_HASH, hash_password(password))
    print(SAVED.format(file=ENV_FILE))
    if PASSWORD_HASH in os.environ:
        print(SHADOWED.format(name=PASSWORD_HASH, file=ENV_FILE), file=sys.stderr)
    return 0
