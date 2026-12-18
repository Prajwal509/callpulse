import hashlib
import hmac
import json

import pytest

from app.config import get_settings


# Signature failures: 401, and the event must not be stored.
@pytest.mark.parametrize("signature", [
    "",                          # missing value
    "sha256=" + "0" * 64,        # wrong digest
    "md5=abc",                   # wrong scheme
    "sha256=not-hex",            # garbage
], ids=["empty", "wrong-digest", "wrong-scheme", "garbage"])
def test_bad_signature_rejected_and_not_stored(run, signature):
    r = run.send(run.queued("c1", 0), signature=signature)
    assert r.status_code == 401
    assert run.stats()["total_calls"] == 0


def test_missing_signature_header_rejected(run, client):
    r = client.post("/webhooks/calls", content=json.dumps(run.queued("c1", 0)))
    assert r.status_code == 401
    assert run.stats()["total_calls"] == 0


# Signature covers the exact raw bytes: re-serialising the same JSON differently must fail.
def test_signature_is_over_raw_body(run):
    ev = run.queued("c1", 0)
    signed_for = json.dumps(ev).encode()
    good_sig = run.send(signed_for).request.headers["x-signature"]
    assert run.send(json.dumps(ev, indent=2).encode(), signature=good_sig).status_code == 401


# Malformed bodies: 400, and nothing stored for the run.
@pytest.mark.parametrize("mutate", [
    lambda e: b"{not json",
    lambda e: b"[]",
    lambda e: {k: v for k, v in e.items() if k != "event_id"},
    lambda e: {k: v for k, v in e.items() if k != "run_id"},
    lambda e: {k: v for k, v in e.items() if k != "occurred_at"},
    lambda e: {**e, "occurred_at": "yesterday"},
    lambda e: {**e, "occurred_at": 1736985127},
    lambda e: {**e, "event_id": ""},
    lambda e: {**e, "event_id": 123},
    lambda e: {k: v for k, v in e.items() if k != "call_id"},
    lambda e: {**e, "data": "not-an-object"},
    lambda e: {**e, "call_id": "a\u0000b"},
], ids=["invalid-json", "not-object", "no-event_id", "no-run_id", "no-occurred_at", "bad-occurred_at",
        "numeric-occurred_at", "empty-event_id", "numeric-event_id", "queued-no-call_id", "data-not-object", "nul-char"])
def test_malformed_body_rejected_and_not_stored(run, mutate):
    body = mutate(run.queued("c1", 0))
    assert run.send(body).status_code == 400
    assert run.stats()["total_calls"] == 0


# Per-type required fields and allowed values.
@pytest.mark.parametrize("build", [
    lambda r: r.event("call.answered", 0, call_id="c1"),                                 # no agent_id
    lambda r: r.event("call.ringing", 0, call_id="c1"),                                  # no agent_id
    lambda r: r.event("call.ended", 0, call_id="c1", data={}),                           # no reason
    lambda r: r.event("call.ended", 0, call_id="c1", data={"reason": "transferred"}),    # unknown reason
    lambda r: r.event("agent.status_changed", 0, agent_id="a1", data={"status": "lunch"}),
    lambda r: r.event("agent.status_changed", 0, data={"status": "available"}),          # no agent_id
], ids=["answered-no-agent", "ringing-no-agent", "ended-no-reason", "ended-bad-reason", "bad-status", "status-no-agent"])
def test_type_specific_fields_enforced(run, build):
    assert run.send(build(run)).status_code == 400


def test_unknown_type_accepted_but_ignored(run):
    r = run.send(run.event("call.transferred", 0, call_id="c1"))
    assert r.status_code == 200 and r.json()["status"] == "ignored"
    assert run.stats()["total_calls"] == 0


def test_timestamp_with_offset_is_accepted(run):
    ev = {**run.queued("c1", 0), "occurred_at": "2026-01-16T05:20:00+05:30"}
    assert run.send(ev).status_code == 200


def test_duplicate_delivery_stored_once(run):
    ev = run.queued("c1", 0)
    assert run.send(ev).json()["status"] == "accepted"
    assert run.send(ev).json()["status"] == "duplicate"
    assert run.stats()["total_calls"] == 1


# A redelivered abandon must not double-count, even when other events arrive in between.
def test_duplicate_does_not_double_count_outcomes(run):
    end = run.ended("c1", 30, "abandoned")
    run.send_all(run.queued("c1", 0), end, run.queued("c2", 5), end)
    s = run.stats()
    assert (s["total_calls"], s["abandoned"], s["waiting"]) == (2, 1, 1)


# Dedupe is per run: the same event_id in a different run is a different event.
def test_same_event_id_in_two_runs_both_stored(new_run):
    a, b = new_run(), new_run()
    ev = a.queued("c1", 0)
    assert a.send(ev).json()["status"] == "accepted"
    assert b.send({**ev, "run_id": b.id}).json()["status"] == "accepted"
    assert a.stats()["total_calls"] == b.stats()["total_calls"] == 1


# An explicit "data": null is the same as no data where the type doesn't need it.
def test_null_data_accepted(run):
    run.send_all(run.queued("c1", 0), {**run.answered("c1", 10), "data": None})
    assert run.stats()["answered"] == 1


# Types that need data still reject null.
def test_null_data_rejected_when_required(run):
    assert run.send({**run.ended("c1", 10), "data": None}).status_code == 400


# Oversized bodies get 413 (before signature or parsing) and are not stored.
def test_oversized_body_rejected_and_not_stored(run):
    ev = run.queued("c1", 0)
    ev["data"]["pad"] = "x" * 70_000
    assert run.send(ev).status_code == 413
    assert run.stats()["total_calls"] == 0


# --- Gaps found when mapping ASSIGNMENT.md rules to tests ---

# Empty body: unsigned is a signature failure (401); correctly signed is a malformed body (400). Neither is stored.
def test_empty_body(run, client):
    assert client.post("/webhooks/calls", content=b"").status_code == 401
    assert run.send(b"").status_code == 400


# A valid HMAC made with a different secret is still a wrong signature.
def test_signature_with_wrong_secret_rejected(run):
    raw = json.dumps(run.queued("c1", 0)).encode()
    sig = "sha256=" + hmac.new(b"not-the-secret", raw, hashlib.sha256).hexdigest()
    assert run.send(raw, signature=sig).status_code == 401
    assert run.stored_events() == 0


# Hex digits are case-insensitive; uppercase hex is the same signature.
def test_signature_hex_case_insensitive(run):
    raw = json.dumps(run.queued("c1", 0)).encode()
    sig = "sha256=" + hmac.new(get_settings().webhook_secret.encode(), raw, hashlib.sha256).hexdigest().upper()
    assert run.send(raw, signature=sig).status_code == 200


# Signature is checked first: a badly signed body is 401 even if it is also malformed.
def test_bad_signature_wins_over_malformed_body(run):
    assert run.send(b"{not json", signature="sha256=" + "0" * 64).status_code == 401


# occurred_at without a timezone is read as UTC, so it lines up with Z-suffixed events.
def test_occurred_at_without_timezone_is_utc(run):
    queued = {**run.queued("c1", 0), "occurred_at": "2026-01-15T23:50:00"}
    run.send_all(queued, run.answered("c1", 10))
    assert run.stats()["avg_wait_seconds"] == 10.0


# Unknown types only need the common fields; type-specific ones are not checked.
def test_unknown_type_without_call_id_is_ignored(run):
    r = run.send(run.event("call.transferred", 0))
    assert r.status_code == 200 and r.json()["status"] == "ignored"
    assert run.stored_events() == 0


# Unknown type with a broken common field is still a malformed body.
def test_unknown_type_with_bad_occurred_at_rejected(run):
    assert run.send({**run.event("call.transferred", 0), "occurred_at": "soon"}).status_code == 400


# Retries: every redelivery gets 2xx so the vendor stops retrying, and only one row exists.
def test_redelivery_always_2xx(run):
    ev = run.queued("c1", 0)
    assert [run.send(ev).status_code for _ in range(4)] == [200] * 4
    assert run.stored_events() == 1
