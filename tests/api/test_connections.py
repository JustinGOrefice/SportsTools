"""How many connections the service holds open, tried on a real server on this computer."""

import asyncio
import http.client
import socket
import threading
import time
from collections.abc import Callable, Iterator

import pytest
import uvicorn
from starlette.types import Receive, Scope, Send
from uvicorn.server import ServerState

from sportstools.api import connections
from sportstools.api.connections import Connection

# More than the two computers' own buffers take, so that the rest stays with the server.
LARGE = 30_000_000

# Long enough for a slow runner. A test that passes waits for none of it.
PATIENCE = 20

STALLED = {
    "nothing sent": b"",
    "part of the headers": b"POST /quick HTTP/1.1\r\nHost: localhost\r\nX-Made-Up: ",
    "part of the body": b"POST /quick HTTP/1.1\r\nHost: localhost\r\nContent-Length: 10\r\n\r\n12",
}


class App:
    """Answers at once, but for /slow, which waits until the test lets it go on. /large says when
    it has handed its answer over."""

    def __init__(self) -> None:
        self.began = threading.Semaphore(0)
        self.go_on = threading.Event()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        while (await receive()).get("more_body"):
            pass
        if scope["path"] == "/slow":
            self.began.release()
            await asyncio.to_thread(self.go_on.wait, PATIENCE)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        if scope["path"] == "/large":
            await send({"type": "http.response.body", "body": bytes(LARGE)})
            self.began.release()
            return
        await send({"type": "http.response.body", "body": b"answered"})


class Wire(asyncio.Transport):
    """A connection's far end, which is not told at once that the connection was ended."""

    ended = False

    def abort(self) -> None:
        self.ended = True

    def get_write_buffer_size(self) -> int:
        return 0


def wait_until(met: Callable[[], bool]) -> None:
    until = time.monotonic() + PATIENCE
    while not met() and time.monotonic() < until:
        time.sleep(0.001)


@pytest.fixture
def app() -> App:
    return App()


@pytest.fixture
def connect(app: App, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], socket.socket]]:
    """Opens a connection to a server that holds three at most, and waits until the server has
    taken it up: it may do that after it has answered an earlier one."""
    monkeypatch.setattr(connections, "MOST_CONNECTIONS", 3)
    config = uvicorn.Config(app, port=0, http=Connection, lifespan="off", log_level="critical")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    wait_until(lambda: server.started)
    address = server.servers[0].sockets[0].getsockname()
    opened: list[socket.socket] = []

    def connect() -> socket.socket:
        new = socket.create_connection(address, timeout=PATIENCE)
        opened.append(new)
        held = server.server_state.connections
        wait_until(lambda: new.getsockname() in [getattr(one, "client", None) for one in [*held]])
        return new

    yield connect
    app.go_on.set()
    for connection in opened:
        connection.close()
    server.should_exit = True
    thread.join()


def ask(connection: socket.socket, path: str) -> None:
    connection.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())


def answer(connection: socket.socket) -> bytes:
    response = http.client.HTTPResponse(connection)
    response.begin()
    return response.read()


def is_open(connection: socket.socket, wait: float = 0.3) -> bool:
    """Whether the server still holds a connection it has nothing to say on."""
    connection.settimeout(wait)
    try:
        return connection.recv(1) != b""
    except TimeoutError:
        return True
    except ConnectionError:
        return False


@pytest.mark.parametrize("sent", STALLED.values(), ids=STALLED)
def test_one_over_the_limit_takes_the_place_of_the_one_that_stalled_longest(
    connect: Callable[[], socket.socket], sent: bytes
) -> None:
    stalled = [connect() for _ in range(3)]
    for connection in stalled:
        connection.sendall(sent)

    new = connect()
    ask(new, "/quick")
    answered = answer(new)
    left = [is_open(connection) for connection in stalled]

    assert answered == b"answered"
    assert left == [False, True, True]


def test_many_leave_as_many_as_the_limit(connect: Callable[[], socket.socket]) -> None:
    stalled = [connect() for _ in range(40)]

    new = connect()
    ask(new, "/quick")
    answered = answer(new)
    left = [is_open(connection, 0.05) for connection in stalled]

    assert answered == b"answered"
    assert left == [False] * 38 + [True] * 2


def test_each_one_that_gives_way_is_another_before_the_first_is_told(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "MOST_CONNECTIONS", 3)
    config = uvicorn.Config(app, lifespan="off", log_level="critical")
    config.load()
    state = ServerState()
    wires = [Wire() for _ in range(5)]
    loop = asyncio.new_event_loop()

    for wire in wires:
        Connection(config, state, {}, loop).connection_made(wire)
    loop.close()

    assert [wire.ended for wire in wires] == [True, True, False, False, False]
    assert len(state.connections) == 3


@pytest.mark.parametrize("sent", STALLED.values(), ids=STALLED)
def test_a_request_being_answered_keeps_its_place(
    app: App, connect: Callable[[], socket.socket], sent: bytes
) -> None:
    first = connect()
    ask(first, "/slow")
    began = app.began.acquire(timeout=PATIENCE)
    stalled = [connect() for _ in range(2)]
    for connection in stalled:
        connection.sendall(sent)

    new = connect()
    ask(new, "/quick")
    answered = [answer(new)]
    left = [is_open(connection) for connection in stalled]
    app.go_on.set()
    answered.append(answer(first))

    assert began
    assert answered == [b"answered", b"answered"]
    assert left == [False, True]


def test_an_answer_still_on_its_way_arrives_whole(
    app: App, connect: Callable[[], socket.socket]
) -> None:
    slow = connect()
    ask(slow, "/large")
    handed_over = app.began.acquire(timeout=PATIENCE)
    for _ in range(3):
        connect()

    # Windows takes all of it at once, so there this can't fail.
    arrived = answer(slow)

    assert handed_over
    assert len(arrived) == LARGE


def test_answers_nobody_reads_do_not_push_out_one_just_opened(
    app: App, connect: Callable[[], socket.socket]
) -> None:
    unread = [connect() for _ in range(2)]
    for connection in unread:
        ask(connection, "/large")
    handed_over = [app.began.acquire(timeout=PATIENCE) for _ in unread]
    opened = connect()

    connect()
    ask(opened, "/quick")
    answered = answer(opened)

    assert handed_over == [True, True]
    assert answered == b"answered"


def test_with_every_request_being_answered_the_first_gives_way(
    app: App, connect: Callable[[], socket.socket]
) -> None:
    slow = []
    for _ in range(3):
        slow.append(connect())
        ask(slow[-1], "/slow")
    began = [app.began.acquire(timeout=PATIENCE) for _ in slow]

    new = connect()
    ask(new, "/quick")
    answered = [answer(new)]
    first_left = is_open(slow[0])
    app.go_on.set()
    answered += [answer(connection) for connection in slow[1:]]

    assert began == [True] * 3
    assert answered == [b"answered"] * 3
    assert not first_left


def test_a_connection_waits_anew_after_each_answer(connect: Callable[[], socket.socket]) -> None:
    used, *stalled = [connect() for _ in range(3)]
    ask(used, "/quick")
    answered = [answer(used)]

    new = connect()
    ask(new, "/quick")
    answered.append(answer(new))
    left = [is_open(connection) for connection in (used, *stalled)]

    assert answered == [b"answered", b"answered"]
    assert left == [True, False, True]
