from fastapi import APIRouter, Depends, Query
from psycopg import Connection

from app.db import get_conn
from app.stats import Stats, get_stats

router = APIRouter()


# Contract stats for one run, read from the projections.
@router.get("/api/stats", response_model=Stats, response_model_by_alias=True)
def stats(run_id: str = Query(min_length=1), conn: Connection = Depends(get_conn)) -> Stats:
    return get_stats(conn, run_id)
