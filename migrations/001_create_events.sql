-- Append-only log of every accepted webhook event; event_id PK makes redelivery a no-op (ON CONFLICT DO NOTHING).
CREATE TABLE events (
    event_id     TEXT        PRIMARY KEY,
    run_id       TEXT        NOT NULL,
    type         TEXT        NOT NULL,
    occurred_at  TIMESTAMPTZ NOT NULL,             -- vendor (simulated) clock, not receipt time
    call_id      TEXT,                             -- set for call.* events
    agent_id     TEXT,                             -- set for call.ringing/answered and agent.status_changed
    data         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    payload      JSONB       NOT NULL,             -- full original body, kept for audit and replay
    received_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Per-run reads (replay, recent activity) in vendor-time order.
CREATE INDEX events_run_occurred_idx ON events (run_id, occurred_at);
