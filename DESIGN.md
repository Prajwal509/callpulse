# CallPulse design

## High-level design

One FastAPI service and one Postgres database. Each webhook is written to an append-only event log and, **in the same transaction**, folded into small "current state" tables. Stats and the dashboard read only those tables. After each commit the browser gets a "run X changed" notice over SSE and re-fetches that run's snapshot.

```mermaid
flowchart LR
    V[Vendor / simulator] -- "POST /webhooks/calls" --> W
    subgraph App["FastAPI app (Docker on Render)"]
        W["Webhook<br/>64 KB cap → 413 · HMAC → 401<br/>validate → 400 · unknown type → 200"]
        P["Projections<br/>(commutative upserts)"]
        B["Broadcaster (in-process)"]
        R["/api/stats · /api/runs/{id}/snapshot"]
        E["/api/stream (SSE)"]
        H["/healthz"]
    end
    subgraph DB["Postgres (Neon / local compose)"]
        EV[(events)]
        PR[(calls · agents · runs)]
    end
    W -- "one transaction" --> EV
    W -- "only if newly inserted" --> P --> PR
    W -- "after commit" --> B --> E -- "update {run_id}" --> UI[Dashboard]
    UI -- "re-fetch on update + reconnect" --> R --> PR
    K["cron-job.org<br/>(GitHub Actions backup)"] -- "every 5 min" --> H
```

The request commits **before** replying `200`. An acknowledged event is never lost, and `/api/stats` reflects it immediately.

## Low-level design

**Data model** (plain numbered SQL migrations, applied on startup under an advisory lock):

| Table | Key | Holds |
|---|---|---|
| `events` | `(run_id, event_id)` | Raw payload and parsed fields. Append-only; the duplicate guard, and kept for audit and replay. |
| `calls` | `(run_id, call_id)` | `queued_at`, `answered_at` and the agent who answered, `ended_at` and the reason, caller, queue |
| `agents` | `(run_id, agent_id)` | `status`, `status_at`, `status_event_id`, name. Only agents that sent a status event appear. |
| `runs` | `run_id` | `last_occurred_at` (the run's simulated "now"), `first_seen_at` |

**Call state** is derived from **which timestamps are set**, not from a status field that each event overwrites:
- `queued`, `answered` and `ended` each fill only their own column, and the earliest value wins.
- The answering agent and the end reason come from the event whose timestamp won.
- `ringing` only ensures the call row exists.

The stats are counts over those columns:
- answered = `answered_at` is set;
- abandoned = reason `abandoned` and never answered;
- in progress = answered and not ended;
- waiting = neither answered nor ended.

The 20-second SLA compares `answered_at - queued_at` with `interval '20 seconds'` inside Postgres, so 20.000s counts and 20.001s doesn't, with no floating-point error. A call with no `queued_at` has no wait: it's excluded from the average and counts as outside the SLA.

**Duplicates:** `INSERT … ON CONFLICT (run_id, event_id) DO NOTHING RETURNING`. The state tables change only when a row was actually inserted, so a redelivery changes nothing and still gets `200`, which stops the vendor retrying. That includes 20 concurrent copies of one event, which is tested. Dedupe is per run because a real redelivery has the same `run_id`, and the contract doesn't promise event ids are unique across runs.

**Ordering:** every merge rule is commutative, so all 24 arrival orders of one call's events give the same state (tested):
- call timestamps use `LEAST`;
- agent status is guarded by `WHERE (new.status_at, new.event_id) > (old.status_at, old.event_id)`, so the latest `occurred_at` wins and `event_id` deterministically breaks ties;
- the run clock uses `GREATEST`.

Row locks from the upserts serialize concurrent writes to the same call. Every transaction locks rows in the same order (`runs`, then `calls`/`agents`), so they can't deadlock.

**Live dashboard:**
- SSE messages carry only a `run_id`. The page re-fetches the full snapshot, debounced to one fetch every 250 ms, and a sequence number discards responses that arrive after a newer request.
- Every reconnect reloads the run list and snapshot, so a lost message or a dropped connection can't leave the page wrong.

## Three trade-offs

1. **Updating the state tables inside the request, not through a queue and a worker.** Stats are correct the moment we reply, and there's nothing extra to run on a free tier. The cost: every webhook pays for the extra row writes, and a run's events all update the same `runs` row. At scale this flips (see below).
2. **Stored state tables, not computing stats from the event log on every read.** Reads stay small and fast whatever the size of the log. The cost: every merge rule must stay order-independent, and changing a rule means rebuilding the tables from `events`. The replay command for that isn't built yet.
3. **SSE "changed" notices plus a full re-fetch, not pushing small changes.** Very little state on either side, missed messages heal themselves, and reconnecting is the same code as first load. The cost: one snapshot query per viewer per burst of updates, and the broadcaster only works on a single instance.

Smaller choice: fields that drive the stats are validated strictly. Display-only fields (`data.from`, `queue`, `name`) are optional, so a cosmetic omission never drops an event that counts.

## Scaling to 10k accounts at 5k events/sec

5,000 events/s on average, planning for about 25,000/s peaks, is about 430M events (about 200 GB) a day and about 15,000 row writes/s. The correctness rules above stay the same: idempotent insert, order-independent merges, notify then re-fetch. What changes is where each step runs.

```mermaid
flowchart LR
    V[Vendors] --> LB[Load balancer] --> WH["Webhook pods ×N<br/>per-account HMAC, validate"]
    WH -- "key account:run · 2xx after ack" --> Q[(Kafka / Redpanda)]
    Q --> C["Projector consumers<br/>batches of 500"] --> PG[("Postgres, partitioned<br/>by account / time")] --> RR[(Read replicas)]
    C -- "changed(account, run)" --> RD[(Redis pub/sub)] --> SSE[SSE pods] --> UI[Dashboards]
    UI --> API["Read API + 1 s Redis cache"] --> RR
    C -.-> DLQ[(Dead-letter topic)]
```

1. **Per-account secrets and tenant isolation:**
   - each account has its own webhook URL, `/webhooks/{account_id}`, and its own encrypted secret, with two active at once so secrets can be rotated without downtime;
   - `account_id` leads every key and every query;
   - the read API takes the account from the user's session, never from a query parameter, with Postgres row-level security as a backstop;
   - per-account rate limits stop one noisy tenant from starving the others.
2. **A queue between the webhook and the database:**
   - webhooks produce to Kafka and reply `2xx` only after the broker confirms the write, so an accepted event is never lost and a slow database never makes the vendor time out;
   - if the broker is down, the webhook replies `503` and the vendor's retries slow things down;
   - delivery is at-least-once, so duplicates are still dropped by the idempotent insert.
3. **Per-call summary tables, updated on write:**
   - the same tables, now updated by consumers in batches: one multi-row insert of events, upserts for new events only, and one run-clock update per run;
   - the consumer marks a message done only after the database commit, so a crash just replays a batch;
   - for very large runs, a `run_stats` row of counters, updated from each call's state before and after the event, makes `/api/stats` a single-row read.
4. **Partitioning by account and run:**
   - the queue is keyed by `account_id:run_id`, so one consumer owns each run and consumers don't compete for the same rows;
   - `events` is partitioned by day, with sub-partitions by account, so retention is dropping old partitions instead of running `DELETE`;
   - the state tables are partitioned by account;
   - when one database server saturates, shard by `account_id` (Citus or a shard map). Every query already carries it.
5. **Redis pub/sub for SSE fan-out:**
   - consumers publish one combined change message per run per batch, so any SSE pod can serve any viewer;
   - snapshots come from read replicas through a 1-second cache, so 100 viewers of one run cost about one query a second.
6. **Horizontal webhook workers:**
   - with no database work, webhook pods are stateless async CPU work, autoscaled on request rate;
   - consumers scale up to the partition count, and SSE and read pods scale independently;
   - request traffic uses a connection pooler, while migrations keep a direct connection;
   - the main metrics to watch: how far consumers lag behind (how stale the dashboard is), the dead-letter topic, 4xx/5xx counts by account, and p99 ingest latency.

## Cuts, known bugs, next steps

**Cut:**
- a command to rebuild the state tables from the event log;
- an alert when the SLA drops below a threshold (the SLA tile only changes colour);
- an AI feature;
- auth on the dashboard and `/api/*`;
- live updates across multiple instances;
- structured logs, metrics and error tracking.

**Known bugs and limitations:**
- Wait times only change when a new event arrives for the run, because they follow the run's simulated clock.
- If `call.answered` has an earlier `occurred_at` than `call.queued`, the wait is negative and counts as inside the SLA. The contract doesn't define this case.
- Agent-status ties are broken by comparing `event_id` as text, which is deterministic but arbitrary.
- Display-only fields that aren't strings are dropped silently.
- The keep-alive depends on an external pinger (cron-job.org, with GitHub Actions as a backup whose schedule is best-effort). If both miss for 15 minutes, Render sleeps, and its ~30–50 s cold start outlasts the simulator's retries. Render's own internal health checks don't count as traffic.

**With two more days:**
1. The rebuild command, plus a test that replaying the log reproduces the state tables exactly.
2. Postgres `LISTEN/NOTIFY` for live updates across instances, dashboard auth, and SLA alerts.
3. Structured logs, Sentry and a `/metrics` endpoint.
4. The first scaling steps: `account_id` and per-account secrets, then a load test to find the single-instance ceiling before adding the queue.
