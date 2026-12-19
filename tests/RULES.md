# ASSIGNMENT.md rules → tests

Every rule in ASSIGNMENT.md and where it is checked. `W` = `test_webhook.py`, `S` = `test_stats.py`, `D` = `test_dashboard.py`, `C` = `test_concurrency.py`, `sim` = `simulator/sim.mjs` (run in CI on two seeds).

## Webhook contract

| Rule | Test |
|---|---|
| POST JSON body with `event_id`, `run_id`, `type`, `occurred_at` | W `test_malformed_body_rejected_and_not_stored` (no-event_id, no-run_id, no-occurred_at) |
| `call.queued` needs `call_id` (`data.from`/`data.queue` are display-only, not required) | W `…[queued-no-call_id]` |
| `call.ringing` / `call.answered` need `call_id` + `agent_id` | W `test_type_specific_fields_enforced` |
| `call.ended` needs `data.reason` ∈ completed/abandoned | W `test_type_specific_fields_enforced`, `test_null_data_rejected_when_required` |
| `agent.status_changed` needs `agent_id`, `data.status` ∈ available/on_call/break/offline | W `test_type_specific_fields_enforced` |
| `call.ringing` is not always sent | S `test_outcome_counts` (no ringing), sim `skipped_ringing` |
| `occurred_at` is vendor time, not receipt time | S `test_call_events_in_any_order`, D `test_waiting_wait_uses_run_clock` |
| "Now" for waiting is the latest `occurred_at` seen in the run | D `test_waiting_wait_uses_run_clock`, `test_run_clock_never_moves_backwards` |
| Same event may be delivered more than once | W `test_duplicate_delivery_stored_once`, `test_duplicate_does_not_double_count_outcomes`, `test_redelivery_always_2xx`; C `test_concurrent_duplicates_stored_once`; sim `duplicates` |
| `run_id` groups calls and agents; agent ids unique to a run | S `test_runs_are_isolated`, W `test_same_event_id_in_two_runs_both_stored` |
| `X-Signature: sha256=<hex>` HMAC-SHA256 of the raw body | W `test_signature_is_over_raw_body`, `test_signature_hex_case_insensitive` |
| Wrong signature → 401, not stored | W `test_bad_signature_rejected_and_not_stored`, `test_missing_signature_header_rejected`, `test_signature_with_wrong_secret_rejected`, `test_empty_body`, `test_bad_signature_wins_over_malformed_body` |
| 2xx means received | every accepted-path test asserts 200; W `test_redelivery_always_2xx` |
| Invalid JSON → 400, not stored | W `…[invalid-json]`, `…[not-object]`, `test_empty_body` |
| Missing required fields → 400, not stored | W `test_malformed_body_rejected_and_not_stored`, `test_type_specific_fields_enforced` |
| Unparseable `occurred_at` → 400, not stored | W `…[bad-occurred_at]`, `…[numeric-occurred_at]`, `test_unknown_type_with_bad_occurred_at_rejected` |
| Parseable `occurred_at` variants accepted (offset, no timezone = UTC) | W `test_timestamp_with_offset_is_accepted`, `test_occurred_at_without_timezone_is_utc` |
| Unknown event types → 2xx, ignored | W `test_unknown_type_accepted_but_ignored`, `test_unknown_type_without_call_id_is_ignored` |
| Events arrive late or out of order | S `test_call_events_in_any_order` (all 24 orders), `test_late_ringing_after_end`, `test_agent_older_status_arriving_late_is_ignored`; C `test_concurrent_events_for_one_call`; sim `out_of_order`, `late_after_end` |
| 3 s response timeout, up to 3 retries | Synchronous commit-then-reply; sim reports `retries=0` locally and on Render |
| Production hardening (not in contract): body > 64 KB → 413; `data: null` = `{}`; NUL chars → 400 | W `test_oversized_body_rejected_and_not_stored`, `test_null_data_accepted`, `…[nul-char]` |

## Stats contract

| Rule | Test |
|---|---|
| `GET /api/stats?run_id=` returns the documented JSON shape | S `test_unknown_run_is_all_zeros` (exact dict) |
| `total_calls` = distinct calls | S `test_outcome_counts`, `test_duplicate_does_not_double_count_outcomes` |
| `answered` = answered, ended or not | S `test_outcome_counts`, `test_answered_call_ending_abandoned_is_not_abandoned` |
| `abandoned` = ended `abandoned` **without** being answered | S `test_answered_call_ending_abandoned_is_not_abandoned`, `test_ended_completed_without_answer` |
| `in_progress` = answered, not ended | S `test_outcome_counts` |
| `waiting` = not answered, not ended | S `test_outcome_counts`, `test_only_waiting_calls_divides_by_nothing` |
| `avg_wait_seconds` = mean(answered − queued), 1 decimal | S `test_outcome_counts`, `test_avg_wait_rounded_to_one_decimal` |
| `sla_percent` = answered within ≤ 20 s / (answered + abandoned) × 100 | S `test_outcome_counts`, `test_sla_boundary_is_inclusive_to_the_millisecond`; sim `sla_boundary` |
| `agents` by current status = latest `occurred_at` | S `test_agent_status_latest_occurred_at_wins`, `test_agents_counted_by_status`, `test_agent_older_status_arriving_late_is_ignored` |
| Ties in status time resolve the same regardless of arrival order | S `test_agent_status_tie_is_order_independent` |
| Agents with no status event are not counted | S `test_unannounced_agent_not_counted`; sim `unannounced_agent` |
| Run with no events → all zeros, not an error | S `test_unknown_run_is_all_zeros`; sim `empty_run` |
| Nothing to divide by → `avg_wait_seconds` and `sla_percent` are 0 | S `test_only_waiting_calls_divides_by_nothing`, `test_unknown_run_is_all_zeros` |
| Missing `call.queued`: still counted, no wait, outside SLA | S `test_call_without_queued_event`, `test_abandoned_without_queued_counts` |
| Answer timestamped before queue (not in contract): wait clamped to 0 | S `test_answer_before_queue_is_zero_wait` |
| Counts exact; decimals within 0.5 | sim, all checks |

## Dashboard (Core #2)

| Rule | Test |
|---|---|
| Calls waiting, with how long each has waited | D `test_waiting_wait_uses_run_clock`, `test_run_clock_never_moves_backwards` |
| Agents and their current status | D `test_agent_shows_current_call` |
| The stats-contract metrics | D `test_unknown_run_snapshot_is_empty` (snapshot embeds `/api/stats`) |
| Recent calls with their outcome | D `test_recent_outcomes` |
| Updates without a refresh; recovers after losing connection | D `test_broadcaster_fan_out_and_overflow`; manual browser check (app restarted mid-run, page re-synced) |

## Not testable in code (checked by hand)

| Rule | How it's met |
|---|---|
| Deployed to a public URL the simulator can reach | Render + Neon; sim `--pack all` passes on seeds 1 and 4242 against it |
| Free hosts sleep | `.github/workflows/keepalive.yml` pings `/healthz` every 5 min |
| README runs from a clean machine in ≤ 5 commands; `.env.example` lists every variable | Steps rerun from a clean copy; CI runs the same commands |
| No secrets in the repo | `.env`, `.env.*` ignored; production secret generated by Render |
| Free tiers only; real commit history | Render free, Neon free, GitHub Actions; no squashing |
