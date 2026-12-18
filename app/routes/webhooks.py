import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from psycopg import Connection
from pydantic import ValidationError

from app.broadcast import broadcaster
from app.config import get_settings
from app.db import get_conn
from app.projections import apply_event
from app.schemas import WebhookEvent
from app.security import verify_signature
from app.store import insert_event

log = logging.getLogger(__name__)
router = APIRouter()


# Real events are a few hundred bytes; anything far larger is rejected before it is buffered or stored.
MAX_BODY_BYTES = 64 * 1024


# Read the body up to MAX_BODY_BYTES, failing fast on a declared or actual oversize (413).
async def read_capped_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="body too large")
    body = bytearray()
    async for chunk in request.stream():  # also covers chunked bodies with no Content-Length
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="body too large")
    return bytes(body)


# Runs before a DB connection is taken: read the raw bytes and reject bad signatures with 401.
async def signed_body(request: Request, x_signature: str | None = Header(default=None)) -> bytes:
    body = await read_capped_body(request)
    if not verify_signature(body, x_signature, get_settings().webhook_secret):
        log.warning("webhook rejected: bad signature")
        raise HTTPException(status_code=401, detail="invalid signature")
    return body


# Parse and validate the event; any malformed body (bad JSON, missing fields, bad occurred_at) is a 400.
def parse_event(body: bytes) -> WebhookEvent:
    # Postgres text/jsonb cannot hold NUL characters, so reject them here as malformed instead of failing with a 500.
    if b"\\u0000" in body:
        raise HTTPException(status_code=400, detail="NUL characters are not allowed")
    try:
        return WebhookEvent.model_validate_json(body)
    except ValidationError as e:
        errors = e.errors(include_url=False, include_input=False, include_context=False)
        log.warning("webhook rejected: malformed body: %s", errors)
        raise HTTPException(status_code=400, detail=errors) from None


# Webhook intake: verify, validate, ignore unknown types, store exactly once, and commit before replying 2xx.
@router.post("/webhooks/calls")
def receive_event(body: bytes = Depends(signed_body), conn: Connection = Depends(get_conn)) -> dict:
    ev = parse_event(body)
    if not ev.is_known:
        log.info("ignoring unknown event type %s (%s)", ev.type, ev.event_id)
        return {"status": "ignored"}
    # Log insert and projection update commit together; a redelivered event changes nothing.
    with conn.transaction():
        stored = insert_event(conn, ev, body.decode())
        if stored:
            apply_event(conn, ev)
    # Tell live dashboards only after the commit, so their re-fetch sees this event.
    if stored:
        broadcaster.publish(ev.run_id)
    return {"status": "accepted" if stored else "duplicate"}
