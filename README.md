# CallPulse

A service that takes in call-center webhook events and shows a live supervisor dashboard.

## Prerequisites

| Tool | Version | Check |
|---|---|---|
| Git | any recent | `git --version` |
| Docker Engine (or Docker Desktop) | 24 or newer, running | `docker info` |
| Docker Compose plugin | v2.20 or newer | `docker compose version` |

Nothing else is needed. Python and Postgres run inside the containers. Port `8000` on your machine must be free.

## Setup and start

Run these from a terminal:

```bash
git clone https://github.com/Prajwal509/callpulse.git
```

```bash
cd callpulse
```

Copy the sample environment file. On macOS, Linux or Git Bash:

```bash
cp .env.example .env
```

On Windows PowerShell, use this instead:

```powershell
Copy-Item .env.example .env
```

Build and start the app and its database:

```bash
docker compose up --build
```

It is ready when the log shows `Application startup complete`. The first run downloads images and installs dependencies, so it takes a few minutes. Database migrations run automatically on startup.

## Check it is running

In a second terminal:

```bash
curl http://localhost:8000/healthz
```

You should get back `{"status":"ok"}`. You can also open the URL in a browser.

## Local URLs

| What | URL |
|---|---|
| Health check (app and database) | http://localhost:8000/healthz |
| API docs (auto-generated) | http://localhost:8000/docs |

## Environment variables

These are set in `.env`; `.env.example` shows safe sample values.

| Variable | Purpose | Sample |
|---|---|---|
| `WEBHOOK_SECRET` | Shared secret for verifying the webhook `X-Signature` HMAC-SHA256 header | `dev-secret` |
| `DATABASE_URL` | Postgres connection string. Ignored under `docker compose`, which points the app at its own database container. | `postgresql://callpulse:callpulse@localhost:5432/callpulse` |
| `LOG_LEVEL` | Python logging level | `INFO` |

## Stop and reset

```bash
docker compose down
```

Stops the containers. Stored data is kept.

```bash
docker compose down -v
```

Stops the containers **and deletes the database volume**.

## Time spent

To be filled in at submission.
