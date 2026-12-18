-- Dedupe per run: a redelivery always has the same run_id, and nothing in the contract says event_ids are unique across runs.
ALTER TABLE events DROP CONSTRAINT events_pkey;
ALTER TABLE events ADD PRIMARY KEY (run_id, event_id);
