from psycopg import Connection

from app.schemas import WebhookEvent

# Every merge rule is commutative (earliest timestamp wins, or latest for agent status), so any arrival order
# of the same events ends in the same state. Called once per newly stored event, in the insert's transaction.

# Upsert a call row. Each event fills only its own columns; LEAST ignores NULLs, so a column keeps the earliest value.
UPSERT_CALL = """
INSERT INTO calls (run_id, call_id, queued_at, answered_at, agent_id, ended_at, end_reason, caller, queue)
VALUES (%(run_id)s, %(call_id)s, %(queued_at)s, %(answered_at)s, %(agent_id)s, %(ended_at)s, %(end_reason)s,
        %(caller)s, %(queue)s)
ON CONFLICT (run_id, call_id) DO UPDATE SET
    queued_at   = LEAST(calls.queued_at, EXCLUDED.queued_at),
    answered_at = LEAST(calls.answered_at, EXCLUDED.answered_at),
    agent_id    = CASE WHEN EXCLUDED.answered_at < calls.answered_at OR calls.answered_at IS NULL
                       THEN COALESCE(EXCLUDED.agent_id, calls.agent_id) ELSE calls.agent_id END,
    ended_at    = LEAST(calls.ended_at, EXCLUDED.ended_at),
    end_reason  = CASE WHEN EXCLUDED.ended_at < calls.ended_at OR calls.ended_at IS NULL
                       THEN COALESCE(EXCLUDED.end_reason, calls.end_reason) ELSE calls.end_reason END,
    caller      = COALESCE(calls.caller, EXCLUDED.caller),
    queue       = COALESCE(calls.queue, EXCLUDED.queue)
"""

# Upsert agent status; only an event later than the stored one (by occurred_at, then event_id) replaces it.
UPSERT_AGENT = """
INSERT INTO agents (run_id, agent_id, name, status, status_at, status_event_id)
VALUES (%(run_id)s, %(agent_id)s, %(name)s, %(status)s, %(at)s, %(event_id)s)
ON CONFLICT (run_id, agent_id) DO UPDATE SET
    name = COALESCE(EXCLUDED.name, agents.name),
    status = EXCLUDED.status,
    status_at = EXCLUDED.status_at,
    status_event_id = EXCLUDED.status_event_id
WHERE (EXCLUDED.status_at, EXCLUDED.status_event_id) > (agents.status_at, agents.status_event_id)
"""

# Advance the run's simulated clock to the latest occurred_at seen.
UPSERT_RUN = """
INSERT INTO runs (run_id, last_occurred_at) VALUES (%(run_id)s, %(at)s)
ON CONFLICT (run_id) DO UPDATE SET last_occurred_at = GREATEST(runs.last_occurred_at, EXCLUDED.last_occurred_at)
"""


# Display-only data fields aren't type-checked by the schema; keep them only if they're strings.
def _str(v: object) -> str | None:
    return v if isinstance(v, str) else None


# Map one event to the projection columns it sets (everything else stays NULL, so it can't overwrite).
def _call_params(ev: WebhookEvent) -> dict:
    p = dict(run_id=ev.run_id, call_id=ev.call_id, queued_at=None, answered_at=None, agent_id=None,
             ended_at=None, end_reason=None, caller=None, queue=None)
    if ev.type == "call.queued":
        p.update(queued_at=ev.occurred_at, caller=_str(ev.data.get("from")), queue=_str(ev.data.get("queue")))
    elif ev.type == "call.answered":
        p.update(answered_at=ev.occurred_at, agent_id=ev.agent_id)
    elif ev.type == "call.ended":
        p.update(ended_at=ev.occurred_at, end_reason=ev.data["reason"])
    # call.ringing sets nothing: it only makes sure the call exists.
    return p


# Fold one newly stored event into the calls/agents/runs projections.
def apply_event(conn: Connection, ev: WebhookEvent) -> None:
    conn.execute(UPSERT_RUN, {"run_id": ev.run_id, "at": ev.occurred_at})
    if ev.type.startswith("call."):
        conn.execute(UPSERT_CALL, _call_params(ev))
    elif ev.type == "agent.status_changed":
        conn.execute(UPSERT_AGENT, {
            "run_id": ev.run_id, "agent_id": ev.agent_id, "name": _str(ev.data.get("name")),
            "status": ev.data["status"], "at": ev.occurred_at, "event_id": ev.event_id,
        })
