from concurrent.futures import ThreadPoolExecutor

# Real parallel requests: sync endpoints run in a threadpool, each with its own pooled DB connection.
WORKERS = 10


def parallel(fn, items):
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(fn, items))


# The same event delivered many times at once: exactly one is accepted, one row stored, counted once.
def test_concurrent_duplicates_stored_once(run):
    ev = run.answered("c1", 10)
    statuses = [r.json()["status"] for r in parallel(run.send, [ev] * 20)]
    assert sorted(statuses) == ["accepted"] + ["duplicate"] * 19
    assert run.stored_events() == 1
    assert run.stats()["answered"] == 1


# All of one call's events (and agent updates) at once: the upserts race but the result is always correct.
def test_concurrent_events_for_one_call(new_run):
    for _ in range(5):
        r = new_run()
        events = [r.queued("c1", 0), r.event("call.ringing", 8, call_id="c1", agent_id="a1"), r.answered("c1", 10),
                  r.ended("c1", 70), r.status("a1", 11, "on_call"), r.status("a1", 71, "available")]
        assert all(resp.status_code == 200 for resp in parallel(r.send, events + events))  # with duplicates
        s = r.stats()
        assert (s["total_calls"], s["answered"], s["in_progress"], s["waiting"], s["avg_wait_seconds"]) == (1, 1, 0, 0, 10.0)
        assert s["agents"]["available"] == 1 and r.stored_events() == 6
