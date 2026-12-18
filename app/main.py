import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from psycopg import Connection

from app.config import get_settings
from app.db import close_pool, get_conn, open_pool
from app.migrate import run_migrations
from app.routes import stats, webhooks


# Startup: configure logging, open the DB pool, apply migrations. Shutdown: close the pool.
@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    pool = open_pool(settings.database_url)
    run_migrations(pool)
    yield
    close_pool()


app = FastAPI(title="CallPulse", lifespan=lifespan)

# Route modules, one per area of the API.
app.include_router(webhooks.router)
app.include_router(stats.router)


# Liveness + DB reachability probe for the host and uptime pinger.
@app.get("/healthz")
def healthz(conn: Connection = Depends(get_conn)) -> dict:
    conn.execute("SELECT 1")
    return {"status": "ok"}
