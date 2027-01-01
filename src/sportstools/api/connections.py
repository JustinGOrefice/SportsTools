"""How many connections the web service holds open at once.

uvicorn sets no end to them, nor to how long a request may take to arrive, and each costs memory,
most with a body half sent. Its own limit (`limit_concurrency`) answers everyone with an error
while it is reached, the owner too, for as long as those connections stay open.
"""

import asyncio
import time

from uvicorn.protocols.http.h11_impl import H11Protocol

# A browser opens a few to a service, and a proxy one for each request it passes on at the same
# time, so the owner's devices stay far below this.
MOST_CONNECTIONS = 100


class Connection(H11Protocol):
    """uvicorn's connection, of which at most MOST_CONNECTIONS are open.

    Each one over that takes the place of another. Some wait for a request, or the rest of one, and
    the others are being answered: the larger of these two groups gives up the one that has gone
    longest without finishing an answer. So connections that stall leave a long answer alone, and
    ones that never read their answer don't push out one that was just opened. With more requests
    than that at once the oldest loses its answer, as refusing the new one would let a hundred that
    take their time keep everyone out.

    Over https a connection counts from the end of its handshake. asyncio ends one that doesn't
    finish that within a minute.
    """

    def connection_made(  # type: ignore[override]  # as uvicorn's own, which takes this transport
        self, transport: asyncio.Transport
    ) -> None:
        super().connection_made(transport)
        self._since = time.monotonic()
        others = [
            other
            for other in self.connections
            if isinstance(other, Connection) and other is not self
        ]
        if len(others) >= MOST_CONNECTIONS:
            waiting = [other for other in others if other.waiting]
            answered = [other for other in others if not other.waiting]
            larger = waiting if len(waiting) >= len(answered) else answered
            gives_way = min(larger, key=lambda other: other._since)
            # Taken out now, as its end is only told of later, and others may come before that.
            self.connections.discard(gives_way)
            gives_way.transport.abort()

    def on_response_complete(self) -> None:
        # From here on it waits for the next request.
        self._since = time.monotonic()
        super().on_response_complete()

    @property
    def waiting(self) -> bool:
        """Whether a request, or the rest of one, is to arrive, with no answer still on its way."""
        arriving = self.cycle is None or self.cycle.response_complete or self.cycle.more_body
        # To uvicorn an answer is complete once it is handed over here, sent or not.
        return arriving and not self.transport.get_write_buffer_size()
