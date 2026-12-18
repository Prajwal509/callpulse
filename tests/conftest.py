import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.config import get_settings
from app.main import app

T0 = datetime(2026, 1, 15, 23, 50, tzinfo=UTC)


# Create the test database (named in DATABASE_URL) if it doesn't exist, so tests never touch dev data.
def ensure_database(url: str) -> None:
    name = conninfo_to_dict(url)["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            admin.execute(f'CREATE DATABASE "{name}"')


# One app instance for the whole session; entering the client runs the lifespan (DB pool + migrations).
@pytest.fixture(scope="session")
def client():
    ensure_database(get_settings().database_url)
    with TestClient(app) as c:
        yield c


# A fresh run per test: unique run_id isolates tests sharing one database, with helpers to build/send/read.
class Run:
    def __init__(self, client: TestClient):
        self.client = client
        self.id = f"test-{uuid4().hex[:12]}"

    # Build a contract-shaped event `at` seconds after T0, with a unique event_id.
    def event(self, type: str, at: float, **fields) -> dict:
        occurred = (T0 + timedelta(seconds=at)).isoformat().replace("+00:00", "Z")
        return {"event_id": f"{self.id}-{uuid4().hex[:8]}", "run_id": self.id, "type": type,
                "occurred_at": occurred, **fields}

    # POST a dict (as JSON) or raw bytes; signs with the real secret unless a signature is given.
    def send(self, body: dict | bytes, signature: str | None = None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        if signature is None:
            signature = "sha256=" + hmac.new(get_settings().webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.client.post("/webhooks/calls", content=raw,
                                headers={"content-type": "application/json", "x-signature": signature})

    # Send each event and assert it was accepted.
    def send_all(self, *events: dict) -> None:
        for ev in events:
            assert self.send(ev).status_code == 200, ev

    # Rows actually stored in the events log for this run (bypasses the API).
    def stored_events(self) -> int:
        with psycopg.connect(get_settings().database_url) as conn:
            return conn.execute("SELECT count(*) FROM events WHERE run_id = %s", (self.id,)).fetchone()[0]

    def stats(self) -> dict:
        r = self.client.get("/api/stats", params={"run_id": self.id})
        assert r.status_code == 200
        return r.json()

    # Event builders for the common call lifecycle steps.
    def queued(self, call: str, at: float) -> dict:
        return self.event("call.queued", at, call_id=call, data={"from": "+15550100", "queue": "support"})

    def answered(self, call: str, at: float, agent: str = "a1") -> dict:
        return self.event("call.answered", at, call_id=call, agent_id=agent)

    def ended(self, call: str, at: float, reason: str = "completed") -> dict:
        return self.event("call.ended", at, call_id=call, data={"reason": reason})

    def status(self, agent: str, at: float, status: str) -> dict:
        return self.event("agent.status_changed", at, agent_id=agent, data={"status": status, "name": agent})


# Factory for tests that need several runs; `run` is the common single-run case.
@pytest.fixture
def new_run(client):
    return lambda: Run(client)


@pytest.fixture
def run(new_run) -> Run:
    return new_run()
