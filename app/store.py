from psycopg import Connection
from psycopg.types.json import Jsonb

from app.schemas import WebhookEvent


# Insert the event once per run; returns True if newly stored, False if this (run_id, event_id) was already seen (redelivery).
def insert_event(conn: Connection, ev: WebhookEvent, raw_body: str) -> bool:
    row = conn.execute(
        """
        INSERT INTO events (event_id, run_id, type, occurred_at, call_id, agent_id, data, payload)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
        ON CONFLICT (run_id, event_id) DO NOTHING
        RETURNING event_id
        """,
        (ev.event_id, ev.run_id, ev.type, ev.occurred_at, ev.call_id, ev.agent_id, Jsonb(ev.data), raw_body),
    ).fetchone()
    return row is not None
