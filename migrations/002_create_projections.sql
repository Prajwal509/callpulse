-- Current state of each call, merged from its events so the result doesn't depend on arrival order.
CREATE TABLE calls (
    run_id       TEXT        NOT NULL,
    call_id      TEXT        NOT NULL,
    queued_at    TIMESTAMPTZ,                      -- earliest call.queued
    answered_at  TIMESTAMPTZ,                      -- earliest call.answered
    agent_id     TEXT,                             -- agent on the earliest call.answered
    ended_at     TIMESTAMPTZ,                      -- earliest call.ended
    end_reason   TEXT,                             -- reason on the earliest call.ended
    caller       TEXT,                             -- data.from (display only)
    queue        TEXT,                             -- data.queue (display only)
    PRIMARY KEY (run_id, call_id)
);

-- Latest known status per agent; only agents that sent agent.status_changed appear here.
CREATE TABLE agents (
    run_id           TEXT        NOT NULL,
    agent_id         TEXT        NOT NULL,
    name             TEXT,
    status           TEXT        NOT NULL,
    status_at        TIMESTAMPTZ NOT NULL,         -- occurred_at of the event that set status
    status_event_id  TEXT        NOT NULL,         -- tie-breaker when two events share occurred_at
    PRIMARY KEY (run_id, agent_id)
);

-- One row per run: its simulated "now" (latest occurred_at seen) and when we first heard of it.
CREATE TABLE runs (
    run_id            TEXT        PRIMARY KEY,
    last_occurred_at  TIMESTAMPTZ NOT NULL,
    first_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
