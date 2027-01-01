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

    Each one over that takes the place of another: of those whose request has not arrived in
    full, the one that has waited for it the longest. A browser sends a request at once, so
    that is one that stalled. Only when every request is being answered does it take the place
    of the one begun first.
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
            gives_way = min(others, key=lambda other: (not other.waiting, other._since))
            # Taken out now, as its end is only told of later, and others may come before that.
            self.connections.discard(gives_way)
            gives_way.transport.abort()

    def on_response_complete(self) -> None:
        # From here on it waits for the next request.
        self._since = time.monotonic()
        super().on_response_complete()

    @property
    def waiting(self) -> bool:
        """Whether a request, or the rest of one, is still to arrive."""
        return self.cycle is None or self.cycle.response_complete or self.cycle.more_body
