import itertools

import pytest

ZERO_AGENTS = {"available": 0, "on_call": 0, "break": 0, "offline": 0}


def test_unknown_run_is_all_zeros(run):
    assert run.stats() == {"total_calls": 0, "answered": 0, "abandoned": 0, "in_progress": 0, "waiting": 0,
                           "avg_wait_seconds": 0, "sla_percent": 0, "agents": ZERO_AGENTS}


def test_run_id_is_required(client):
    assert client.get("/api/stats").status_code == 422


# Every outcome at once: completed, abandoned, in progress, waiting.
def test_outcome_counts(run):
    run.send_all(
        run.queued("done", 0), run.answered("done", 10), run.ended("done", 60),
        run.queued("gone", 0), run.ended("gone", 15, "abandoned"),
        run.queued("talk", 0), run.answered("talk", 30, "a2"),
        run.queued("wait", 0),
    )
    s = run.stats()
    assert (s["total_calls"], s["answered"], s["abandoned"], s["in_progress"], s["waiting"]) == (4, 2, 1, 1, 1)
    assert s["avg_wait_seconds"] == 20.0          # (10 + 30) / 2
    assert s["sla_percent"] == pytest.approx(33.3)  # 1 within 20s / (2 answered + 1 abandoned)


# Exactly 20.000s is within SLA; 20.001s is not.
def test_sla_boundary_is_inclusive_to_the_millisecond(run):
    run.send_all(run.queued("in", 0), run.answered("in", 20.0),
                 run.queued("out", 0), run.answered("out", 20.001))
    assert run.stats()["sla_percent"] == 50.0


# No call.queued: still counted, no wait time, and outside SLA.
def test_call_without_queued_event(run):
    run.send_all(run.queued("c1", 0), run.answered("c1", 10),
                 run.answered("ghost", 5), run.ended("ghost", 50))
    s = run.stats()
    assert (s["total_calls"], s["answered"]) == (2, 2)
    assert s["avg_wait_seconds"] == 10.0   # only c1 has a wait
    assert s["sla_percent"] == 50.0        # ghost counts in the denominator, not the numerator


def test_abandoned_without_queued_counts(run):
    run.send_all(run.ended("c1", 10, "abandoned"))
    s = run.stats()
    assert (s["total_calls"], s["abandoned"], s["waiting"], s["sla_percent"]) == (1, 1, 0, 0)


# Arrival order must not matter: every permutation of one call's events gives the same stats.
def test_call_events_in_any_order(new_run):
    results = set()
    for perm in itertools.permutations(range(4)):
        r = new_run()
        events = [r.queued("c1", 0), r.event("call.ringing", 8, call_id="c1", agent_id="a1"),
                  r.answered("c1", 10), r.ended("c1", 70)]
        r.send_all(*(events[i] for i in perm))
        s = r.stats()
        results.add((s["answered"], s["in_progress"], s["waiting"], s["avg_wait_seconds"]))
    assert results == {(1, 0, 0, 10.0)}


# call.ringing arriving after the call ended changes nothing.
def test_late_ringing_after_end(run):
    run.send_all(run.queued("c1", 0), run.answered("c1", 10), run.ended("c1", 70))
    before = run.stats()
    run.send_all(run.event("call.ringing", 8, call_id="c1", agent_id="a1"))
    assert run.stats() == before


# Agent status is the one with the latest occurred_at, not the last to arrive.
def test_agent_status_latest_occurred_at_wins(run):
    run.send_all(run.status("a1", 100, "break"), run.status("a1", 0, "available"), run.status("a1", 50, "on_call"))
    assert run.stats()["agents"] == {**ZERO_AGENTS, "break": 1}


def test_agents_counted_by_status(run):
    run.send_all(run.status("a1", 0, "available"), run.status("a2", 0, "on_call"),
                 run.status("a3", 0, "break"), run.status("a4", 0, "offline"), run.status("a5", 0, "available"))
    assert run.stats()["agents"] == {"available": 2, "on_call": 1, "break": 1, "offline": 1}


# An agent who takes calls but never sends a status event is not counted.
def test_unannounced_agent_not_counted(run):
    run.send_all(run.status("a1", 0, "available"), run.queued("c1", 0), run.answered("c1", 5, agent="silent"))
    assert run.stats()["agents"] == {**ZERO_AGENTS, "available": 1}


# Agents and calls are scoped to their run.
def test_runs_are_isolated(new_run):
    a, b = new_run(), new_run()
    a.send_all(a.queued("c1", 0), a.status("a1", 0, "available"))
    assert b.stats()["total_calls"] == 0 and b.stats()["agents"] == ZERO_AGENTS


# --- Gaps found when mapping ASSIGNMENT.md rules to tests ---

# "abandoned" means ended as abandoned *without being answered*; an answered call stays answered.
def test_answered_call_ending_abandoned_is_not_abandoned(run):
    run.send_all(run.queued("c1", 0), run.answered("c1", 5), run.ended("c1", 40, "abandoned"))
    s = run.stats()
    assert (s["answered"], s["abandoned"], s["in_progress"], s["waiting"]) == (1, 0, 0, 0)


# Ended as completed but never answered: counts as a call, but not answered, abandoned or waiting.
def test_ended_completed_without_answer(run):
    run.send_all(run.queued("c1", 0), run.ended("c1", 30))
    s = run.stats()
    assert (s["total_calls"], s["answered"], s["abandoned"], s["waiting"], s["in_progress"]) == (1, 0, 0, 0, 0)


# Nothing to divide by: only waiting calls means avg_wait and sla are 0, not an error.
def test_only_waiting_calls_divides_by_nothing(run):
    run.send_all(run.queued("c1", 0), run.queued("c2", 5))
    s = run.stats()
    assert (s["waiting"], s["avg_wait_seconds"], s["sla_percent"]) == (2, 0, 0)


# Decimals are rounded to one place.
def test_avg_wait_rounded_to_one_decimal(run):
    run.send_all(run.queued("c1", 0), run.answered("c1", 1.0), run.queued("c2", 0), run.answered("c2", 2.05))
    assert run.stats()["avg_wait_seconds"] == pytest.approx(1.5, abs=0.05)


# An answer timestamped before its queue event counts as a zero wait, not a negative one.
def test_answer_before_queue_is_zero_wait(run):
    run.send_all(run.queued("c1", 10), run.answered("c1", 4), run.queued("c2", 0), run.answered("c2", 4))
    assert (run.stats()["avg_wait_seconds"], run.stats()["sla_percent"]) == (2.0, 100.0)


# Two status events with the same occurred_at: whichever wins, it must not depend on arrival order.
def test_agent_status_tie_is_order_independent(new_run):
    outcomes = set()
    for order in ((0, 1), (1, 0)):
        r = new_run()
        events = [r.status("a1", 10, "break"), r.status("a1", 10, "available")]
        # Same event_ids in both runs so the tie-break sees identical inputs.
        events[0]["event_id"], events[1]["event_id"] = "e-tie-1", "e-tie-2"
        r.send_all(*(events[i] for i in order))
        outcomes.add(tuple(sorted((k, v) for k, v in r.stats()["agents"].items() if v)))
    assert len(outcomes) == 1


# Agent statuses: a later status that arrives first is not overwritten by an older one arriving late.
def test_agent_older_status_arriving_late_is_ignored(run):
    run.send_all(run.status("a1", 60, "offline"), run.status("a1", 0, "available"))
    assert run.stats()["agents"]["offline"] == 1
