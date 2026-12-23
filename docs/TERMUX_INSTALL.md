# sika_x7 on Android with Termux + Ubuntu

Run **sika_x7 QUANTx Engine with Dashboard** locally on an Android phone using
Termux plus `proot-distro` Ubuntu. The server stays bound to loopback; you view
the terminal in Brave/Chrome on the same device.

> **Install Termux from [F-Droid](https://f-droid.org/packages/com.termux/) or
> [GitHub Releases](https://github.com/termux/termux-app/releases)** — avoid
> outdated Play Store builds, which often fail during `pkg update`.

---

## 1. Install `proot-distro` and Ubuntu (in Termux)

```bash
pkg update && pkg upgrade -y
pkg install -y proot-distro

# Keeps Android from killing the server when you switch to the browser
termux-wake-lock

proot-distro install ubuntu
proot-distro login ubuntu
```

If Ubuntu is already installed, just run `termux-wake-lock && proot-distro login ubuntu`.

> **Battery tip:** Android **Settings → Apps → Termux → Battery → Unrestricted**
> so the server survives in the background while the chart is open.

---

## 2. Install Prerequisites (inside Ubuntu)

```bash
apt update && apt install -y git curl ca-certificates python3
```

sika_x7 needs **Python 3.12+**. Ubuntu 24.04 ships 3.12; on Ubuntu 22.04 the
system Python is 3.10, so let `uv` fetch a suitable interpreter:

```bash
uv python install 3.12        # only needed when python3 --version is < 3.12
```

Install `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env" 2>/dev/null || export PATH="$HOME/.local/bin:$PATH"
uv --version
```

---

## 3. Clone the Repository

> **Important:** Clone into Ubuntu's home directory (`~`), **not**
> `/storage/emulated/0` or `/sdcard`. Android shared storage blocks Linux
> symlinks, which makes `uv` fail while creating `.venv`.

```bash
cd ~
git clone -b main https://github.com/Ayehnor99/sika-x7-agent.git
cd ~/sika-x7-agent
```

---

## 4. Start the Server

If another Python virtual environment is active (for example `(swarm)`),
deactivate it first — otherwise `uv` warns that `VIRTUAL_ENV` does not match `.venv`:

```bash
deactivate 2>/dev/null || true
cd ~/sika-x7-agent
uv run sika-x7 serve
```

`uv run` creates/syncs `.venv` automatically; `uv sync` beforehand is optional
but recommended on a fresh clone.

By default the server listens **locally on the phone only**:

```text
http://127.0.0.1:8060
```

`--host` / `--port` are available (`uv run sika-x7 serve --help`). Non-loopback
binds are **refused** unless you pass `--allow-public` *and* either terminate
TLS at a reverse proxy with `SIKA_TLS_TERMINATED=1` or explicitly accept
plaintext with `--insecure-public`. Do not expose the terminal on public Wi-Fi.

---

## 5. Get Your Session API Key & Open the App

Open a second Termux session (swipe from the left edge → **New Session**), log
into Ubuntu, and print the key:

```bash
proot-distro login ubuntu
cat ~/.sika-x7/api_key
```

The path is configurable with `SIKA_KEY_FILE`. The key is created on first
serve when `SIKA_API_KEY` is unset, written with mode `600` in a `700`
directory, and only its fingerprint is printed to stderr.

> **Key rotation:** without `SIKA_API_KEY` set, **every restart generates a new
> key** and overwrites the file. Set a stable `SIKA_API_KEY` in `.env` (see
> below) if you do not want to re-paste the key after each restart.

Open **Brave** or **Chrome** at `http://127.0.0.1:8060`, paste the key into the
**Access key (session only)** popup, and tap **Use Key**.

> The key is kept in that tab's `sessionStorage` only (never `localStorage` or
> disk), so you will paste it again after closing the tab — or after a server
> restart that rotated the key.

---

## 6. Optional: Environment Configuration

```bash
cd ~/sika-x7-agent
cp .env.example .env
chmod 600 .env
```

`serve` reads `.env` from the working directory (override with `SIKA_ENV_FILE`),
so start it from the repository root.

| Variable | Purpose |
| --- | --- |
| `SIKA_API_KEY` | Fixed session API key; set it to avoid key rotation on restart |
| `SIKA_KEY_FILE` | Custom path for the generated key file (default `~/.sika-x7/api_key`) |
| `OPENROUTER_API_KEY` | Read-only `btc_lord` copilot and the smart media query planner |
| `YOUTUBE_API_KEY` / `TAVILY_API_KEY` | Video Pulse search, news briefs and music lookup |
| `SIKA_SEARXNG_URL` | Self-hosted SearXNG endpoint (`SEARXNG_URL` also accepted) |
| `SIKA_PQC_KEY_PASSPHRASE` | Encrypts the local post-quantum keyring at rest |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | **Not required** for charts, order flow, SMC or Risk Intel. Never grant trading or withdrawal permissions. |

Restart `uv run sika-x7 serve` after editing `.env`.

---

## 7. Starting & Updating Later

**Start again after closing Termux:**

```bash
# In Termux
termux-wake-lock
proot-distro login ubuntu

# Inside Ubuntu
cd ~/sika-x7-agent
uv run sika-x7 serve
```

**Optional shortcut (inside Ubuntu):**

```bash
echo 'alias sika="cd ~/sika-x7-agent && { deactivate 2>/dev/null || true; }; uv run sika-x7 serve"' >> ~/.bashrc
source ~/.bashrc
```

Now `sika` starts the terminal.

**Update to the latest version:**

```bash
cd ~/sika-x7-agent
git pull --ff-only
uv run sika-x7 serve
```

**Stop the server:** `Ctrl + C` in the serving terminal. Run
`termux-wake-unlock` in Termux afterwards if you want to save battery.

---

## Troubleshooting

| Issue | Fix |
| --- | --- |
| `failed to symlink file ... Operation not permitted (os error 1)` | Project is on `/sdcard`. Save `.env`, then re-clone into `~/sika-x7-agent` and delete the old `.venv`. |
| `warning: VIRTUAL_ENV=... does not match .venv` | `deactivate` the other environment before `uv run sika-x7 serve`. |
| `requires a different Python: 3.12.* not in 3.10.*` | `uv python install 3.12` (or `uv sync --python 3.12`) and retry. |
| `~/.sika-x7/api_key: No such file or directory` | Start the server once, or check `SIKA_KEY_FILE`. If `SIKA_API_KEY` is set, no file is generated — use that value. |
| Key stops working after restarting the server | No `SIKA_API_KEY` is set, so a fresh key was generated. Set one in `.env` for a stable key. |
| Server stops after switching to Brave | `termux-wake-lock` in Termux and set Termux battery mode to **Unrestricted**. |
| `uv: command not found` | `export PATH="$HOME/.local/bin:$PATH"` and add it to `~/.bashrc`. |
| Package fails compiling on ARM64 | `apt install -y python3-dev build-essential pkg-config libffi-dev libssl-dev`, then retry. |
| `refusing non-loopback bind without --allow-public` / `refusing non-loopback plaintext HTTP` | Keep the default loopback bind, or use a TLS reverse proxy with `SIKA_TLS_TERMINATED=1` plus `--allow-public`. |
| Browser shows stale UI after `git pull` | Force-reload the tab, or clear site data for `127.0.0.1:8060`. |
| `CERT_NOT_YET_VALID` / TLS errors | Enable Android automatic date & time and resync. |
