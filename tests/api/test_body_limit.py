"""The limit on a request's body, and how little of a larger one is read.

The service is driven here as a web server drives it, one piece of a made-up body at a time,
since the test client hands a body over whole.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Scope

from sportstools.api.app import MOST_BODY, SECURITY_HEADERS, TOO_LARGE
from sportstools.api.engine import Engine
from sportstools.api.login import COOKIE, FREE_TRIES, MOST_CHARACTERS, NOT_LOGGED_IN
from tests.api.builders import FROM_APP, log_in, make_client, network_client

# The site as Caddy serves it on the server.
SITE = Path(__file__).parents[2] / "deploy" / "caddy" / "sportstools.caddy"

# A body far over the limit, and how much of it comes at a time.
LARGE = 50_000_000
PIECE = 64 * 1024

# How a request says how long its body is, or that it comes in pieces until it ends.
WITH_LENGTH = {"content-length": str(LARGE)}
IN_PIECES = {"transfer-encoding": "chunked"}


@dataclass(frozen=True)
class Answer:
    """What the service answered, and how much of the body it had read by then."""

    status: int
    headers: Headers
    body: bytes
    read: int


def post(app: ASGIApp, path: str, headers: dict[str, str], size: int = LARGE) -> Answer:
    """Post a body of `size` spaces to the service, as a web server hands it on."""
    read = 0
    read_by_then = None
    messages: list[Message] = []

    async def receive() -> Message:
        nonlocal read
        if read == size:
            return {"type": "http.disconnect"}
        piece = min(PIECE, size - read)
        read += piece
        return {"type": "http.request", "body": b" " * piece, "more_body": read < size}

    async def send(message: Message) -> None:
        nonlocal read_by_then
        messages.append(message)
        if read_by_then is None:
            read_by_then = read

    sent = {"host": "localhost", "content-type": "application/json", **headers}
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(name.lower().encode(), value.encode()) for name, value in sent.items()],
        "client": ("192.0.2.11", 50000),
        "server": ("localhost", 443),
    }
    asyncio.run(app(scope, receive, send))
    start, *rest = messages
    return Answer(
        status=start["status"],
        headers=Headers(raw=start["headers"]),
        body=b"".join(message["body"] for message in rest),
        read=read if read_by_then is None else read_by_then,
    )


def refused(answer: Answer) -> bool:
    """Whether an answer is the service's refusal of a large body: in its words, and with the
    headers every answer has."""
    return (
        answer.status == 413
        and json.loads(answer.body) == {"detail": TOO_LARGE}
        and answer.headers["Cache-Control"] == "no-store"
        and all(answer.headers[name] == value for name, value in SECURITY_HEADERS.items())
    )


@pytest.fixture
def phone(engine: Engine) -> TestClient:
    """A device on the owner's network, not logged in yet."""
    return network_client(engine)


# A request with no session, one the web app did not send, and one from the app once logged in


@pytest.mark.parametrize("headers", [FROM_APP, {}], ids=["from the app", "from elsewhere"])
def test_a_large_body_is_refused_without_a_login(
    phone: TestClient, headers: dict[str, str]
) -> None:
    at_once = post(phone.app, "/api/login", headers | WITH_LENGTH)
    in_pieces = post(phone.app, "/api/login", headers | IN_PIECES)

    assert refused(at_once)
    assert at_once.read == 0
    assert refused(in_pieces)
    # The piece that goes over the limit is the last one read.
    assert in_pieces.read == MOST_BODY + PIECE


def test_a_large_body_from_elsewhere_is_refused_on_this_computer(engine: Engine) -> None:
    app = make_client(engine).app

    at_once = post(app, "/api/bets", WITH_LENGTH)
    in_pieces = post(app, "/api/bets", IN_PIECES)

    assert refused(at_once)
    assert at_once.read == 0
    assert refused(in_pieces)
    assert in_pieces.read == MOST_BODY + PIECE


def test_a_large_body_is_refused_once_logged_in(phone: TestClient) -> None:
    logged_in = log_in(phone)
    headers = FROM_APP | {"cookie": f"{COOKIE}={phone.cookies[COOKIE]}"}

    at_once = post(phone.app, "/api/bets", headers | WITH_LENGTH)
    in_pieces = post(phone.app, "/api/bets", headers | IN_PIECES)

    assert logged_in.is_success
    assert refused(at_once)
    assert at_once.read == 0
    assert refused(in_pieces)
    assert in_pieces.read == MOST_BODY + PIECE


def test_a_path_that_needs_a_login_still_asks_for_it_before_it_reads(phone: TestClient) -> None:
    answer = post(phone.app, "/api/bets", FROM_APP | IN_PIECES)

    assert (answer.status, json.loads(answer.body)) == (401, {"detail": NOT_LOGGED_IN})
    assert answer.read == 0


# Where the limit is


@pytest.mark.parametrize("says_its_length", [True, False], ids=["with its length", "in pieces"])
def test_a_body_at_the_limit_is_read_and_one_byte_more_is_not(
    phone: TestClient, says_its_length: bool
) -> None:
    def answer(size: int) -> Answer:
        length = {"content-length": str(size)} if says_its_length else IN_PIECES
        return post(phone.app, "/api/login", FROM_APP | length, size)

    at_the_limit = answer(MOST_BODY)
    over_it = answer(MOST_BODY + 1)

    # Spaces are no login, which the service can only say once it has read them all.
    assert at_the_limit.status == 422
    assert refused(over_it)


def test_a_length_that_is_no_number_does_not_get_a_body_past_the_limit(phone: TestClient) -> None:
    answer = post(phone.app, "/api/login", FROM_APP | {"content-length": "made-up"})

    assert refused(answer)
    assert answer.read == MOST_BODY + PIECE


def test_the_longest_password_is_far_below_the_limit(phone: TestClient) -> None:
    # JSON writes each of these characters in six bytes, the most it uses for one.
    response = log_in(phone, "\x01" * MOST_CHARACTERS)

    assert response.status_code == 401
    assert len(response.request.content) < MOST_BODY / 10


def test_the_site_s_own_limit_is_a_little_above_the_service_s() -> None:
    """Caddy refuses a body with no words, so one just over the limit is left to the service."""
    found = re.search(r"^\t\tmax_size (\d+)KB$", SITE.read_text(encoding="utf-8"), re.MULTILINE)

    assert found is not None
    # Caddy's KB is 1,000 bytes.
    assert MOST_BODY < int(found[1]) * 1000 < 1.25 * MOST_BODY


# What a refusal leaves as it was


def test_a_request_that_says_it_is_large_is_not_carried_out(phone: TestClient) -> None:
    logged_in = log_in(phone)

    # Logging out reads no body, so only its length tells that it is too large.
    response = phone.post("/api/logout", headers=FROM_APP | WITH_LENGTH)

    assert logged_in.is_success
    assert (response.status_code, response.json()) == (413, {"detail": TOO_LARGE})
    assert phone.get("/api/overview").is_success


def test_a_large_body_is_not_counted_as_a_wrong_password(phone: TestClient) -> None:
    answers = [
        post(phone.app, "/api/login", FROM_APP | IN_PIECES, MOST_BODY + 1)
        for _ in range(FREE_TRIES + 1)
    ]
    response = log_in(phone)

    assert all(refused(answer) for answer in answers)
    # After as many wrong passwords a wait has begun, and the right one is refused too.
    assert response.status_code == 200
