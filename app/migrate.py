import logging
from pathlib import Path

from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
# Arbitrary constant key so concurrent app instances never migrate at the same time.
LOCK_KEY = 727001


# Apply every migrations/*.sql file not yet recorded, in filename order, each in its own transaction.
def run_migrations(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        # Serialize migrations across processes and ensure the bookkeeping table exists.
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            conn.commit()
            applied = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}

            # Run pending files; a failure rolls back that file and stops startup.
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.name in applied:
                    continue
                with conn.transaction():
                    conn.execute(path.read_text())
                    conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
                log.info("applied migration %s", path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
            conn.commit()
