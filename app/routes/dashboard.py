import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from psycopg import Connection

from app.broadcast import broadcaster
from app.dashboard import get_snapshot, list_runs
from app.db import get_conn

router = APIRouter()

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
HEARTBEAT_SECONDS = 15


# The dashboard page itself (JS and CSS are served from /static).
@router.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# Runs for the selector, newest first.
@router.get("/api/runs")
def runs(limit: int = Query(50, ge=1, le=500), conn: Connection = Depends(get_conn)) -> list[dict]:
    return list_runs(conn, limit)


# Full current state of one run; the page loads this on start, on every change notice, and after reconnecting.
@router.get("/api/runs/{run_id}/snapshot")
def snapshot(run_id: str, conn: Connection = Depends(get_conn)) -> dict:
    return get_snapshot(conn, run_id)


# Server-Sent Events: one "update" event per changed run, plus comment heartbeats to keep proxies from timing out.
@router.get("/api/stream")
async def stream(request: Request) -> StreamingResponse:
    async def events():
        async with broadcaster.subscribe() as queue:
            yield "retry: 2000\n\n"  # browser reconnect delay
            while not await request.is_disconnected():
                try:
                    run_id = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
                    yield f"event: update\ndata: {json.dumps({'run_id': run_id})}\n\n"
                except TimeoutError:
                    yield ": heartbeat\n\n"

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)
