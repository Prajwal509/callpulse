from datetime import datetime

from psycopg import Connection

from app.stats import get_stats

RECENT_LIMIT = 25

# Most recent runs first, for the run selector.
RUNS = "SELECT run_id, first_seen_at, last_occurred_at FROM runs ORDER BY first_seen_at DESC LIMIT %s"

NOW = "SELECT last_occurred_at FROM runs WHERE run_id = %s"

# Calls not yet answered or ended, longest-waiting first.
WAITING = """
SELECT call_id, caller, queue, queued_at FROM calls
WHERE run_id = %s AND answered_at IS NULL AND ended_at IS NULL
ORDER BY queued_at NULLS LAST, call_id
"""

# Agents with a known status, plus the call they're currently on (if any).
AGENTS = """
SELECT a.agent_id, a.name, a.status, a.status_at, cur.call_id AS current_call
FROM agents a
LEFT JOIN LATERAL (
    SELECT call_id FROM calls c
    WHERE c.run_id = a.run_id AND c.agent_id = a.agent_id AND c.answered_at IS NOT NULL AND c.ended_at IS NULL
    ORDER BY c.answered_at DESC LIMIT 1
) cur ON true
WHERE a.run_id = %s
ORDER BY a.agent_id
"""

# Calls that have been answered or ended, latest activity first (waiting calls have their own panel).
RECENT = """
SELECT call_id, caller, agent_id, queued_at, answered_at, ended_at, end_reason,
       GREATEST(queued_at, answered_at, ended_at) AS last_at
FROM calls
WHERE run_id = %s AND (answered_at IS NOT NULL OR ended_at IS NOT NULL)
ORDER BY last_at DESC NULLS LAST, call_id
LIMIT %s
"""


# Seconds between two timestamps (never negative), or None when either is unknown.
def _seconds(start: datetime | None, end: datetime | None) -> float | None:
    return round(max((end - start).total_seconds(), 0.0), 1) if start and end else None


# Supervisor-facing outcome label for a call that is no longer waiting.
def _outcome(row: dict) -> str:
    if row["ended_at"] is None:
        return "in_progress"
    if row["answered_at"] is not None:
        return "completed"
    return "abandoned" if row["end_reason"] == "abandoned" else "ended"


def list_runs(conn: Connection, limit: int) -> list[dict]:
    return conn.execute(RUNS, (limit,)).fetchall()


# Everything the dashboard shows for one run; "now" is the run's latest occurred_at (simulated clock).
def get_snapshot(conn: Connection, run_id: str) -> dict:
    run = conn.execute(NOW, (run_id,)).fetchone()
    now = run["last_occurred_at"] if run else None
    waiting = [{**r, "wait_seconds": _seconds(r["queued_at"], now)} for r in conn.execute(WAITING, (run_id,))]
    recent = [
        {**r, "outcome": _outcome(r), "wait_seconds": _seconds(r["queued_at"], r["answered_at"])}
        for r in conn.execute(RECENT, (run_id, RECENT_LIMIT))
    ]
    return {
        "run_id": run_id,
        "now": now,
        "stats": get_stats(conn, run_id).model_dump(by_alias=True),
        "waiting": waiting,
        "agents": conn.execute(AGENTS, (run_id,)).fetchall(),
        "recent": recent,
    }
