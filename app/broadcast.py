import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

# Notifications only say "run X changed"; clients re-fetch the full snapshot, so dropping one is always safe.
QUEUE_SIZE = 100


# In-process fan-out from webhook handlers (worker threads) to SSE streams (event loop).
# Single-instance only; across several instances this would sit on Postgres LISTEN/NOTIFY or Redis.
class Broadcaster:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    # Remember the event loop at startup so threads can hand messages to it.
    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    # Thread-safe: called from sync request handlers after their transaction commits.
    def publish(self, run_id: str) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._fan_out, run_id)

    # Runs on the event loop; a slow subscriber with a full queue just misses this one.
    def _fan_out(self, run_id: str) -> None:
        for queue in self._subscribers:
            try:
                queue.put_nowait(run_id)
            except asyncio.QueueFull:
                pass

    # One queue per SSE connection, removed when the connection ends.
    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[str]]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)


broadcaster = Broadcaster()
