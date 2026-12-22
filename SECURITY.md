# Security Policy

## Supported versions

SIKA-X7 is pre-1.0. Security fixes are applied to the current `main` branch. The latest
release receives fixes at the maintainer's discretion until a formal support matrix is
published.

## Reporting a vulnerability

**Do not open a public issue for a security vulnerability.**

Use a private GitHub Security Advisory for this repository. If that channel is not
available, contact the repository owner through the private address listed in the
repository profile.

Please include:

- affected version or commit,
- deployment mode (`paper`, `testnet`, or `live`),
- impact and reproduction steps,
- whether credentials, trading controls, or user data are exposed,
- any suggested fix or compensating control.

Target acknowledgement: **3 business days**. Target initial triage: **7 business days**.
We will coordinate disclosure after a fix is available.

## Safe harbour

Good-faith research against your own self-hosted instance is welcome. Do not test against
third-party deployments, do not use real trading credentials you do not own, and do not
exfiltrate personal data. Stop testing and report immediately if you encounter real user
data or live trading funds.

## Secret exposure

If a secret is committed or shared:

1. Revoke and rotate the credential at the provider immediately.
2. Remove it from the working tree and, if committed, from Git history.
3. Check provider usage/billing and exchange API key permissions/IP allowlists.
4. Rotate the local `SIKA_API_KEY` and all provider keys present in the same file.
5. Record the incident and review the pre-push checklist in `docs/internal/SECURITY_AUDIT_2026-12-20.md`.

## Deployment baseline

- Bind to loopback by default.
- Use TLS and an explicit host allowlist for any non-loopback access.
- Set a separate `SIKA_ADMIN_API_KEY`.
- Keep `SIKA_ALLOW_LIVE_TRADING` and `SIKA_ALLOW_LIVE_PROMOTION` disabled unless live
  trading has been reviewed and approved.
- Use a trade-only exchange key with IP allowlisting and no withdrawal permission.
- Back up the SQLite ledger and set `SIKA_AUDIT_HMAC_KEY` before production use.
- Run `pytest`, `bandit`, `pip-audit`, and a secret scan before release.
