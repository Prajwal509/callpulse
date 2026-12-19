from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field


# Agent counts by current status; "break" is a Python keyword, so the field is break_ serialized as "break".
class AgentCounts(BaseModel):
    model_config = ConfigDict(validate_by_name=True, serialize_by_alias=True)

    available: int = 0
    on_call: int = 0
    break_: int = Field(0, alias="break")
    offline: int = 0


# Response shape of GET /api/stats, as defined by the stats contract.
class Stats(BaseModel):
    total_calls: int
    answered: int
    abandoned: int
    in_progress: int
    waiting: int
    avg_wait_seconds: float
    sla_percent: float
    agents: AgentCounts


# Call counts for one run. Waits are compared as exact intervals (no float rounding at the 20s boundary);
# calls with no queued time have no wait, so they're excluded from the average and never count as within SLA.
# An answer timestamped before its queue event (clock skew) is clamped to a zero wait.
CALL_TOTALS = """
SELECT
    count(*)                                                                    AS total_calls,
    count(*) FILTER (WHERE answered_at IS NOT NULL)                             AS answered,
    count(*) FILTER (WHERE end_reason = 'abandoned' AND answered_at IS NULL)    AS abandoned,
    count(*) FILTER (WHERE answered_at IS NOT NULL AND ended_at IS NULL)        AS in_progress,
    count(*) FILTER (WHERE answered_at IS NULL AND ended_at IS NULL)            AS waiting,
    avg(extract(epoch FROM GREATEST(answered_at - queued_at, interval '0')))
        FILTER (WHERE answered_at IS NOT NULL AND queued_at IS NOT NULL)        AS avg_wait,
    count(*) FILTER (WHERE answered_at - queued_at <= interval '20 seconds')    AS within_sla
FROM calls
WHERE run_id = %s
"""

AGENT_TOTALS = "SELECT status, count(*) AS n FROM agents WHERE run_id = %s GROUP BY status"


# Compute the contract stats for a run; an unknown or empty run is all zeros.
def get_stats(conn: Connection, run_id: str) -> Stats:
    c = conn.execute(CALL_TOTALS, (run_id,)).fetchone()
    agents = {r["status"]: r["n"] for r in conn.execute(AGENT_TOTALS, (run_id,))}
    offered = c["answered"] + c["abandoned"]
    return Stats(
        total_calls=c["total_calls"],
        answered=c["answered"],
        abandoned=c["abandoned"],
        in_progress=c["in_progress"],
        waiting=c["waiting"],
        avg_wait_seconds=round(float(c["avg_wait"] or 0), 1),
        sla_percent=round(100 * c["within_sla"] / offered, 1) if offered else 0.0,
        agents=AgentCounts.model_validate(agents),
    )
