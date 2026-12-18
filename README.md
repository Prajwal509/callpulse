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
| Dashboard | http://localhost:8000/ |
| Webhook (POST, signed) | http://localhost:8000/webhooks/calls |
| Stats for a run | http://localhost:8000/api/stats?run_id=&lt;run_id&gt; |
| Health check (app and database) | http://localhost:8000/healthz |
| API docs (auto-generated) | http://localhost:8000/docs |

## Run the simulator

The simulator (`simulator/sim.mjs`) needs Node 18 or newer. You don't need Node installed: the command below runs it in a temporary Node container. Run it from the `callpulse` folder while the app is running, in a second terminal:

```bash
docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}/simulator:/sim:ro" node:22-alpine node /sim/sim.mjs --url http://host.docker.internal:8000/webhooks/calls --secret dev-secret --pack clean
```

- `--secret` must match `WEBHOOK_SECRET` in your `.env` (`dev-secret` by default).
- `--pack clean|messy|all` picks the set of checks. `--check <name>` runs one check, and `--rate 3` slows delivery down.
- The JSON report goes to standard output, and a one-line PASS or FAIL per check goes to standard error.
- The first run downloads the `node:22-alpine` image.
- The command works in bash, zsh and PowerShell. In Windows `cmd`, replace `${PWD}` with `%cd%`.

If Node 18 or newer is installed locally, you can run it directly instead:

```bash
node simulator/sim.mjs --url http://localhost:8000/webhooks/calls --secret dev-secret --pack clean
```

## Run the tests

From the `callpulse` folder, after the setup steps above:

```bash
docker compose run --rm --build test
```

- This builds a test image (the app plus `pytest`), starts the database if it isn't already running, and runs everything in `tests/`.
- Tests use their own `WEBHOOK_SECRET` (`test-secret`) and their own database (`callpulse_test`, created automatically). They don't touch your data, and the app doesn't need to be running.
- CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs these tests and the full simulator (`--pack all`, seed 1 plus a seed that changes per run) on every push to `main` and every pull request.
- To run one file or test, add pytest arguments after `test`, for example `docker compose run --rm --build test python -m pytest -q tests/test_stats.py`.

## Environment variables

These are set in `.env`; `.env.example` shows safe sample values.

| Variable | Purpose | Sample |
|---|---|---|
| `WEBHOOK_SECRET` | Shared secret for verifying the webhook `X-Signature` HMAC-SHA256 header | `dev-secret` |
| `DATABASE_URL` | Postgres connection string. Ignored under `docker compose`, which points the app at its own database container. | `postgresql://callpulse:callpulse@localhost:5432/callpulse` |
| `LOG_LEVEL` | Python logging level | `INFO` |

## Deploy (Render + Neon, free tiers)

1. **Database:** create a free project at [neon.tech](https://neon.tech) in region **AWS US West 2 (Oregon)**, the same region as the Render service. Copy its **direct** connection string, not the pooled `-pooler` one; it ends with `?sslmode=require`.
2. **App:** in Render, choose **New → Blueprint** and pick this repository. Render reads [`render.yaml`](render.yaml), asks for `DATABASE_URL` (paste the Neon string), and generates a random `WEBHOOK_SECRET`. Migrations run on startup.
3. **Keep-alive:** Render's free tier sleeps after 15 minutes idle. In GitHub, set the repository variable `KEEPALIVE_URL` to `https://<your-service>.onrender.com/healthz` (**Settings → Secrets and variables → Actions → Variables**). [`.github/workflows/keepalive.yml`](.github/workflows/keepalive.yml) then pings it every 5 minutes.
4. **Check:** run the simulator against the public URL with the secret from Render's **Environment** tab:

```bash
node simulator/sim.mjs --url https://<your-service>.onrender.com/webhooks/calls --secret <WEBHOOK_SECRET> --pack all
```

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
