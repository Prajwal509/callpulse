import asyncio

from app.broadcast import Broadcaster


def snapshot(run):
    r = run.client.get(f"/api/runs/{run.id}/snapshot")
    assert r.status_code == 200
    return r.json()


def test_unknown_run_snapshot_is_empty(run):
    s = snapshot(run)
    assert (s["now"], s["waiting"], s["agents"], s["recent"]) == (None, [], [], [])
    assert s["stats"]["total_calls"] == 0


# Wait time for a waiting call is measured against the run's latest occurred_at, not the wall clock.
def test_waiting_wait_uses_run_clock(run):
    run.send_all(run.queued("c1", 0), run.queued("c2", 10), run.status("a1", 45, "available"))
    waits = {w["call_id"]: w["wait_seconds"] for w in snapshot(run)["waiting"]}
    assert waits == {"c1": 45.0, "c2": 35.0}


# Waiting calls leave the waiting list once answered or abandoned and show up in recent with an outcome.
def test_recent_outcomes(run):
    run.send_all(
        run.queued("done", 0), run.answered("done", 12), run.ended("done", 60),
        run.queued("gone", 0), run.ended("gone", 30, "abandoned"),
        run.queued("talk", 0), run.answered("talk", 25, "a2"),
        run.queued("wait", 0),
    )
    s = snapshot(run)
    assert [w["call_id"] for w in s["waiting"]] == ["wait"]
    recent = {c["call_id"]: (c["outcome"], c["wait_seconds"]) for c in s["recent"]}
    assert recent == {"done": ("completed", 12.0), "gone": ("abandoned", None), "talk": ("in_progress", 25.0)}


def test_agent_shows_current_call(run):
    run.send_all(run.status("a1", 0, "on_call"), run.queued("c1", 0), run.answered("c1", 5, agent="a1"))
    [agent] = snapshot(run)["agents"]
    assert (agent["agent_id"], agent["status"], agent["current_call"]) == ("a1", "on_call", "c1")


def test_new_run_is_listed_first(run, client):
    run.send_all(run.queued("c1", 0))
    assert client.get("/api/runs").json()[0]["run_id"] == run.id


def test_dashboard_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "CallPulse" in r.text


# Broadcaster: every subscriber gets the message; a full queue drops instead of blocking the publisher.
def test_broadcaster_fan_out_and_overflow():
    async def scenario():
        b = Broadcaster()
        b.bind(asyncio.get_running_loop())
        async with b.subscribe() as q1, b.subscribe() as q2:
            for i in range(150):
                b.publish(f"r{i}")
            await asyncio.sleep(0)
            return q1.qsize(), q2.qsize(), q1.get_nowait()

    assert asyncio.run(scenario()) == (100, 100, "r0")


# The run clock is the *latest* occurred_at seen: a late, older event never moves it backwards.
def test_run_clock_never_moves_backwards(run):
    run.send_all(run.queued("c1", 0), run.status("a1", 90, "available"), run.event("call.ringing", 5, call_id="c1", agent_id="a1"))
    assert snapshot(run)["waiting"][0]["wait_seconds"] == 90.0
