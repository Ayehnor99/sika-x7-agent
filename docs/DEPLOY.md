# Deploying sika_x7 (Docker · Railway · Render)

The repo ships a small production image (`Dockerfile`, built from `python:3.12-slim` + `uv`
with dev dependencies excluded) sized for **512 MB RAM** containers such as Railway Free and
Render Free. Frontend assets are prebuilt and committed (`app.js`, `app.css`, fonts) — there is
no Node build step in the container.

## What is in the image

- Runtime Python deps only (`uv sync --frozen --no-dev`): no Playwright, pytest, ruff, bandit or
  pip-audit. Playwright browsers are never installed.
- Non-root user `app` (uid 10001).
- All persistent state defaults into `/data` (override any of these from the platform env):

  | Env var | Default in image | Persists |
  |---|---|---|
  | `SIKA_DATA_DIR` | `/data` | data root |
  | `SIKA_DB` | `/data/sika_x7.db` | main SQLite ledger (+ `-wal`/`-shm`) |
  | `SIKA_PQC_KEY_PATH` | `/data/pqc/keyring.pqc.json` | PQC keyring |
  | `CATALYST_DB_PATH` | `/data/catalyst_cache.sqlite` | catalyst cache |
  | `WAKE_JOURNAL_DB_PATH` | `/data/wake_journal.sqlite` | wake journal |
  | `SIKA_VIDEO_DB` | `/data/video_pulse.db` | Video Pulse store |
  | `SIKA_TA_BOOKING_DB` | `/data/ta_bookings.db` | TA booking codes |
  | `SIKA_KEY_FILE` | `/data/api_key` | auto-generated API key (only if `SIKA_API_KEY` is unset) |

- Healthcheck: `GET /healthz` (Docker `HEALTHCHECK`, Railway `healthcheckPath`, Render
  `healthCheckPath`).

## Required environment variables

| Variable | Why |
|---|---|
| `SIKA_API_KEY` | Shared API key for the dashboard/API. A key made with **Generate new key** replaces it; change this value to discard the generated key and recover access. If unset, a key is generated on first boot and written to `SIKA_KEY_FILE` (`/data/api_key` with the volume mounted). |
| `SIKA_ALLOWED_HOSTS` | Comma-separated `Host` allowlist (default is loopback only). Include the public host **and the platform health-probe host**. On Railway add `healthcheck.railway.app` — the probe sends `Host: healthcheck.railway.app`; without it `TrustedHostMiddleware` returns 400 on `/healthz` and Railway rolls the deploy back. Render uses the service hostname. |
| `RAILWAY_RUN_UID=0` | **Railway only, when a volume is mounted at `/data`.** Railway mounts volumes `root:root`, so the image's non-root `app` user (uid 10001) would get `PermissionError` writing SQLite DBs and the PQC keyring. Setting `RAILWAY_RUN_UID=0` runs the container as root so `/data` is writable (drop the volume instead if you prefer to stay non-root and accept ephemeral state). |
| `SIKA_TLS_TERMINATED=1` | Already set in the image; the platform edge terminates TLS. `serve` refuses plaintext non-loopback otherwise. |
| `PORT` | Injected by Railway/Render; the CMD binds `0.0.0.0:${PORT:-8060}`. |

Optional: `OPENROUTER_API_KEY` (btc_lord chat / Judge), `SIKA_JUDGE_MODEL`,
`SIKA_ADMIN_API_KEY`, `SIKA_TRADE_CONTROL_KEY`, `SIKA_PQC_KEY_PASSPHRASE` (encrypt the PQC
keyring at rest — set before first `/api/security/*` use), `SIKA_TRUST_PROXY_HEADERS=1`
(trust `X-Forwarded-Proto` behind the platform proxy), Telegram/voice keys as needed.
Never commit `.env`; set values in the platform dashboard.

## Railway

1. New Project → Deploy from GitHub repo → Railway reads `railway.toml` (Dockerfile builder,
   healthcheck `/healthz`, restart on failure).
2. Variables: set `SIKA_API_KEY`,
   `SIKA_ALLOWED_HOSTS=<your-service>.up.railway.app,healthcheck.railway.app,127.0.0.1,localhost`
   (add any custom domain too), `RAILWAY_RUN_UID=0` when mounting the `/data` volume (see the
   env table above), and any optional provider keys.
3. Settings → Volumes → add a volume mounted at **`/data`** (persists SQLite DBs, PQC keyring,
   generated API key across redeploys). Remember `RAILWAY_RUN_UID=0` from step 2 — Railway
   volumes are root-owned.
4. Networking → Generate Domain, open it, enter the `SIKA_API_KEY` in the dashboard key sheet.
5. Verify: `curl -fsS https://<your-service>.up.railway.app/healthz` → `{"status":"ok"}`.

## Render (blueprint note)

Render can use the same `Dockerfile` as a Docker web service:

- Service type: **Web Service** → Runtime **Docker** → Dockerfile `./Dockerfile`,
  Docker context `.`, health check path `/healthz`.
- Env vars: `SIKA_API_KEY`, `SIKA_ALLOWED_HOSTS=<your-service>.onrender.com,127.0.0.1,localhost`,
  optional provider keys. Render injects `PORT` automatically.
- Persistent storage: Render **Disks are not available on the Free instance type**. On paid
  instances attach a disk mounted at `/data`. On Free, `/data` is ephemeral — set
  `SIKA_DB=/data/sika_x7.db` (default) accepts re-creation at boot; if you need persistence on
  Free, point DB paths at your own external storage or upgrade.
- Optional `render.yaml` equivalent:

  ```yaml
  services:
    - type: web
      name: sika-x7
      runtime: docker
      dockerfilePath: ./Dockerfile
      healthCheckPath: /healthz
      envVars:
        - key: SIKA_API_KEY
          sync: false
        - key: SIKA_ALLOWED_HOSTS
          sync: false
        # Disk (paid plans only):
        # disk:
        #   name: data
        #   mountPath: /data
        #   sizeGB: 1
  ```

## Local Docker smoke test

```bash
docker build -t sika-x7 .
docker run --rm -p 8060:8060 \
  -e SIKA_API_KEY=labtestkey \
  -e SIKA_ALLOWED_HOSTS=127.0.0.1,localhost \
  -v sika_data:/data \
  sika-x7
curl -fsS http://127.0.0.1:8060/healthz
```

## 512 MB RAM notes

- Single uvicorn process (no workers/fork); the image excludes the dev/Playwright groups and
  the Playwright browser downloads.
- The running server idles around ~250 MB RSS in this repo's test environment; keep an eye on
  memory after enabling heavy optional features (video pulse, voice, long chat histories).
- The ~440 MB venv (measured in the simulated builder: `imageio-ffmpeg` 165 MB bundled ffmpeg,
  pandas 82 MB, numpy 66 MB) is **uncompressed disk footprint, not RAM** — only imported modules
  count against the 512 MB container limit at runtime.
- SQLite WAL files live beside `SIKA_DB` inside `/data`; keep `/data` on the mounted volume so
  they survive restarts.
