from collections.abc import Iterator

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Process-wide connection pool; opened and closed by the app lifespan.
_pool: ConnectionPool | None = None


# Create the pool and block until the database accepts connections. check_connection replaces connections the
# server dropped while idle (e.g. Neon suspending its compute) instead of failing the next request with a 500.
def open_pool(database_url: str) -> ConnectionPool:
    global _pool
    _pool = ConnectionPool(
        database_url, min_size=1, max_size=10, kwargs={"row_factory": dict_row},
        check=ConnectionPool.check_connection, max_idle=300, open=False,
    )
    _pool.open(wait=True, timeout=30)
    return _pool


# Close all pooled connections on shutdown.
def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


# FastAPI dependency: one pooled connection per request, committed on success, rolled back on error.
def get_conn() -> Iterator[Connection]:
    if _pool is None:
        raise RuntimeError("database pool is not open")
    with _pool.connection() as conn:
        yield conn
