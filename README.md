# CallPulse

A service that takes in call-center webhook events and shows a live supervisor dashboard. Design notes are in [DESIGN.md](DESIGN.md).

**Live deployment:** dashboard at https://callpulse-nbrr.onrender.com/, webhook at https://callpulse-nbrr.onrender.com/webhooks/calls. The shared secret is in the submission email.

## Prerequisites

| Tool | Version | Needed for | Check |
|---|---|---|---|
| Git | any recent | cloning | `git --version` |
| Docker Engine or Docker Desktop | 24 or newer, **running** | app, database, tests | `docker info` |
| Docker Compose plugin | v2.20 or newer | app, database, tests | `docker compose version` |
| Python | 3.9 or newer | a virtual environment that installs Node.js for the simulator | `python3 --version` (Windows: `python --version`) |
| curl | any | the health check (optional: a browser works too) | `curl --version` |

You don't need to install Node.js yourself: step 7 installs Node 24 into a Python virtual environment from [requirements-sim.txt](requirements-sim.txt). The app's own Python 3.12 and Postgres 16 run inside the containers. Port `8000` on your machine must be free.

## Setup and start

Run these from a terminal.

**1. Start Docker.** Open the Docker Desktop app (on Linux, start the Docker service) and wait until it says it is running. On macOS you can start it from the terminal:

```bash
open -a Docker
```

Then check that the Docker engine answers. Repeat until this prints a version number instead of an error:

```bash
docker info --format '{{.ServerVersion}}'
```

**2. Clone the repository:**

```bash
git clone https://github.com/Prajwal509/callpulse.git
```

**3. Go into it:**

```bash
cd callpulse
```

**4. Copy the sample environment file.** On macOS, Linux or Git Bash:

```bash
cp .env.example .env
```

On Windows PowerShell, use this instead:

```powershell
Copy-Item .env.example .env
```

**5. Build and start the app and its database:**

```bash
docker compose up --build
```

It's ready when the log shows `Application startup complete`. The first run downloads images and installs dependencies, which takes a few minutes. Database migrations run automatically on startup. **Leave this terminal running.** Open a second terminal, `cd` into the `callpulse` folder again, and use it for everything below.

**6. Check it is running:**

```bash
curl http://localhost:8000/healthz
```

You should get back `{"status":"ok"}`. You can also open the URL in a browser.

**7. Install Node.js for the simulator** into a virtual environment, in the second terminal from the `callpulse` folder. On macOS or Linux:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

On Windows PowerShell, use these two instead (if activation is blocked, first run `Set-ExecutionPolicy -Scope Process Bypass`):

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\Activate.ps1
```

Then, on any system:

```bash
pip install -r requirements-sim.txt
```

```bash
node --version
```

It should print `v24.19.0`. The `node` command only exists while the virtual environment is active: in a new terminal, run the activate command from this step again first.

## Local URLs

| What | URL |
|---|---|
| Dashboard | http://localhost:8000/ |
| Webhook (POST, signed) | http://localhost:8000/webhooks/calls |
| Stats for a run | http://localhost:8000/api/stats?run_id=&lt;run_id&gt; |
| Snapshot used by the dashboard | http://localhost:8000/api/runs/&lt;run_id&gt;/snapshot |
| Health check (app and database) | http://localhost:8000/healthz |
| API docs (auto-generated) | http://localhost:8000/docs |

## Run the simulator

Run these from the `callpulse` folder, in the terminal where you activated the virtual environment (step 7), while the app is running:

```bash
node simulator/sim.mjs --url http://localhost:8000/webhooks/calls --secret dev-secret --pack all
```

If you get `command not found: node`, the virtual environment isn't active in this terminal: run the activate command from step 7, then retry.

**Alternative without the virtual environment.** This runs the same simulator in a temporary `node:22-alpine` container, downloaded on first use. Note that every `node ...` command in this README then has to be written this way, with `host.docker.internal` in place of `localhost`:

```bash
docker run --rm --add-host=host.docker.internal:host-gateway -v "${PWD}/simulator:/sim:ro" node:22-alpine node /sim/sim.mjs --url http://host.docker.internal:8000/webhooks/calls --secret dev-secret --pack all
```

The Docker command works in bash, zsh and PowerShell. In Windows `cmd`, replace `${PWD}` with `%cd%`.

- `--secret` must match `WEBHOOK_SECRET` in your `.env` (`dev-secret` by default).
- `--pack all` runs 10 checks one after another, each as its own run with a new `run_id` (so the dashboard switches runs as it goes), then exits on its own. Ctrl+C stops it early.
- `--pack clean|messy|all` picks the set of checks, and `--check <name>` runs one check. `--seed <n>` changes the data.
- A one-line PASS or FAIL per check goes to standard error, and the JSON report goes to standard output. The command exits non-zero if any check fails.

### Watch the dashboard update live

1. Open http://localhost:8000/ in a browser. "Follow newest run" is on by default, so the page switches to each new run.
2. Run one check slowly enough to watch:

```bash
node simulator/sim.mjs --url http://localhost:8000/webhooks/calls --secret dev-secret --check open_calls --rate 3
```

To test reconnecting, run `docker compose restart app` while a check is running. The badge shows "Reconnecting…", then "Live", and the page reloads the run's full state.

### Against the deployment

1. Open the deployed dashboard at https://callpulse-nbrr.onrender.com/ in a browser. "Follow newest run" switches the page to each new run.
2. Run the simulator with the secret from the submission email:

```bash
node simulator/sim.mjs --url https://callpulse-nbrr.onrender.com/webhooks/calls --secret <WEBHOOK_SECRET> --pack all
```

3. To check one run's numbers, open `https://callpulse-nbrr.onrender.com/api/stats?run_id=<run_id>`, taking a `run_id` from the simulator's JSON output.

The first request can take a few seconds if the deployment has been idle.

## Run the tests

```bash
docker compose run --rm --build test
```

- This builds a test image (the app plus `pytest`), starts the database if needed, and runs everything in `tests/`. The app doesn't need to be running.
- Tests use their own `WEBHOOK_SECRET` (`test-secret`) and their own database (`callpulse_test`, created automatically), so they don't touch your data.
- [tests/RULES.md](tests/RULES.md) maps every rule in the assignment to the test that checks it.
- To run one file, add pytest arguments: `docker compose run --rm --build test python -m pytest -q tests/test_stats.py`.
- CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the tests and the full simulator, on seed 1 plus a seed that changes each run, on every push to `main` and every pull request.

## Environment variables

These are set in `.env`; `.env.example` shows safe sample values.

| Variable | Purpose | Sample |
|---|---|---|
| `WEBHOOK_SECRET` | **The webhook secret.** Used to verify the HMAC-SHA256 in the `X-Signature` header. | `dev-secret` |
| `DATABASE_URL` | Postgres connection string. Ignored under `docker compose`, which points the app at its own database container. | `postgresql://callpulse:callpulse@localhost:5432/callpulse` |
| `LOG_LEVEL` | Python logging level | `INFO` |

## Deploy (Render + Neon, free tiers)

1. **Database:** create a free project at [neon.tech](https://neon.tech) in region **AWS US West 2 (Oregon)**. Copy its **direct** connection string, not the pooled `-pooler` one; it ends with `?sslmode=require`.
2. **App:** in Render, choose **New → Blueprint** and pick this repository. Render reads [`render.yaml`](render.yaml), asks for `DATABASE_URL` (paste the Neon string), and generates a random `WEBHOOK_SECRET`. Migrations run on startup.
3. **Keep-alive:** Render's free tier sleeps after 15 minutes without outside traffic (its own health checks don't count), and waking takes longer than the simulator retries for.
   - **Primary:** a free [cron-job.org](https://cron-job.org) job requesting exactly `https://<your-service>.onrender.com/healthz` every 5 minutes. Its **Test run** should show `200`.
   - **Backup:** in GitHub, go to **Settings → Secrets and variables → Actions → Variables** and set `KEEPALIVE_URL` to the same URL. [`.github/workflows/keepalive.yml`](.github/workflows/keepalive.yml) pings it every 5 minutes. GitHub's schedule is best-effort and can be late, so it isn't relied on alone.
4. **Check:** run the simulator against the public URL with the secret from Render's **Environment** tab, as in [Against the deployment](#against-the-deployment).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker Desktop (or the Docker service), wait until `docker info` works, then retry. |
| `command not found: node` / `'node' is not recognized` | Activate the virtual environment in this terminal (step 7: `source .venv/bin/activate`, or `.venv\Scripts\Activate.ps1` on Windows). |
| `python3: command not found` | Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/). On Windows use `python` instead of `python3`. |
| `port is already allocated` / `address already in use` on 8000 | Stop whatever uses port 8000, or change the left side of `"8000:8000"` in `docker-compose.yml` (and the URLs above). |
| Simulator shows `unexpected responses` with 401s | `--secret` doesn't match `WEBHOOK_SECRET` in `.env`. Restart the app after editing `.env`: `docker compose up -d`. |
| Docker simulator can't connect | Use `host.docker.internal` in the URL, not `localhost`, and keep the `--add-host` flag. |
| First request to the deployment is slow (~3 s) | Neon wakes from idle. The keep-alive prevents this. |
| Keep-alive job reports `404` | The URL has a typo; check the deployment's logs for the path it requested. It must be exactly `https://<your-service>.onrender.com/healthz`. |
| Deployment returns `502` with header `x-render-routing: no-deploy` | Render has no live deploy (failed, cancelled or suspended); it isn't asleep. Check the service's **Events** and **Logs**, then **Manual Deploy → Deploy latest commit**. |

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

~3 hours. 