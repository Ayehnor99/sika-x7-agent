# sika_x7 Post-Quantum Security & CBOM

**Status:** Implemented and verified (`cryptography 51.0.1`, OpenSSL 3.5.9 at time of writing).
**Scope:** server-side post-quantum vault sealing + signatures, honest transport status, and the btc_lord Flag-card badge.
**Honesty rule:** "PQ" on the badge is shown **only** when app-level PQC is available **and** a trusted proxy reports a hybrid post-quantum TLS group (`X25519MLKEM768`). Local/HTTPS without confirmed PQ transport shows **PQ-APP**; unavailable shows **OFF**.

## 1. Architecture

The browser never performs lattice math. Browser WebCrypto ML-KEM/ML-DSA is still an origin-trial / partial feature, and pure-JS lattice libraries are generally unaudited and not constant-time. The FastAPI backend runs audited pyca/cryptography + OpenSSL primitives, and the frontend calls authenticated `/api/security/*` routes with the existing `X-API-Key` session key.

Data flow:
1. Browser sends plaintext X-Ray form JSON (or other text) to `POST /api/security/vault/seal` with `scope`.
2. Backend seals it with RFC 9180 HPKE using `MLKEM768_X25519` + `HKDF-SHA256` + `AES-256-GCM`.
3. Browser stores only the opaque envelope (`v`, `alg`, `kid`, `scope`, `created_at`, `ct_b64`) in `localStorage` (`sikax7_xray_pqc_v1`) and removes plaintext `sikax7_risk_xray_form`.
4. Unlock sends the envelope to `POST /api/security/vault/open` with `expected_scope`; backend verifies scope/alg/kid and AEAD integrity before returning plaintext.
5. Signing (`POST /api/security/sign`) canonicalises JSON (`sort_keys`, compact separators, UTF-8, `allow_nan=False`) and signs with **ML-DSA-65** and a domain-separation context `sika-x7-sig-v1|<scope>`. Verification is exposed through `POST /api/security/verify` and public keys/fingerprints through `GET /api/security/public-keys`.

## 2. Cryptographic Bill of Materials (CBOM)

| Component | Algorithm / Standard | Purpose | Implementation | Key source / storage | Status |
| --- | --- | --- | --- | --- | --- |
| Hybrid KEM | `ML-KEM-768` (FIPS 203) + `X25519` (RFC 7748) = X-Wing (`MLKEM768_X25519`) | HPKE key encapsulation | `cryptography.hazmat.primitives.hpke.KEM.MLKEM768_X25519` | server keyring (`<kid>` entries) | PQ hybrid |
| KDF | `HKDF-SHA256` (RFC 5869) | HPKE key schedule / info binding `sika-x7-pqc-vault-v1|<scope>` | `cryptography.hazmat.primitives.hpke.KDF.HKDF_SHA256` | derived per seal/open | classical + PQ KEM secret |
| AEAD | `AES-256-GCM` (NIST SP 800-38D) | HPKE payload encryption/authentication | `cryptography.hazmat.primitives.hpke.AEAD.AES_256_GCM` | HPKE-derived key | classical, 256-bit |
| HPKE | RFC 9180 | Hybrid public-key encryption suite | `cryptography.hazmat.primitives.hpke.Suite` | base mode, per-key armor | standardized |
| Signature | `ML-DSA-65` (FIPS 204) | Server-side canonical payload signatures (e.g. TA Booking Code records) | `cryptography.hazmat.primitives.asymmetric.mldsa.MLDSA65PrivateKey` | server keyring `mldsa65_seed_b64` | PQ |
| Keystore KDF | `Scrypt` (n=32768, r=8, p=1) | Passphrase-based key wrapping at rest | `cryptography.hazmat.primitives.kdf.scrypt.Scrypt` | `SIKA_PQC_KEY_PASSPHRASE` | classical KDF |
| Keystore AEAD | `AES-256-GCM` | Encrypt keyring at rest | `AESGCM` | Scrypt-derived key + random salt/nonce | classical 256-bit |
| TLS transport (external) | `X25519MLKEM768` (TLS 1.3 hybrid group) | PQ-protected transport when terminated by a PQ-capable proxy (Nginx/OpenSSL 3.5+/Cloudflare Tunnel) | Deployment/proxy | Nginx `ssl_ecdh_curve` | conditional / verified via trusted proxy header |
| Library/runtime | `pyca/cryptography >= 48.0.0` (installed 51.0.1), OpenSSL 3.5.9 | Constant-time primitive implementation | Python wheel | application dependency | audited upstream library; not a formal FIPS module validation of this app |

### Versioning and rotation
- Envelope version: `ENVELOPE_VERSION = 1`.
- Algorithm IDs: `HPKE-MLKEM768-X25519-HKDF_SHA256-AES_256_GCM`, `ML-DSA-65`.
- Keyring entries carry `kid` (`sx7-<8 hex>`), `created_at`, raw private seeds, active kid. New envelopes store `kid`; `verify`/`open` resolve the matching key. Rotation can add entries without breaking old envelopes.
- `canonical_json_bytes()` rejects non-finite JSON numbers and non-canonical types.

## 3. API endpoints

All require `X-API-Key` (constant-time comparison in `create_app`). Errors are safe JSON `{detail, code, message}` via the `PqcError` handler and Phase 0.3 error handler.

| Method | Path | Body / params | Notes |
| --- | --- | --- | --- |
| GET | `/api/security/status` | — | Returns `pqc_available`, `reason`, `transport_mode`, `tls_group`, KEM/sig IDs, `kid`, fingerprints, `keystore_encrypted`, `key_count`, runtime versions |
| GET | `/api/security/public-keys` | — | ML-KEM-768, X25519, ML-DSA-65 public keys + SHA-256 fingerprints per kid |
| POST | `/api/security/vault/seal` | `{plaintext, scope?="xray"}` | 64 KiB plaintext cap; returns opaque envelope |
| POST | `/api/security/vault/open` | `{envelope, expected_scope?="xray"}` | Scope + kid + alg + AEAD check |
| POST | `/api/security/sign` | `{payload, scope?="booking"}` | 128 KiB canonical JSON cap; returns sig + payload SHA-256 |
| POST | `/api/security/verify` | `{payload, sig_b64, kid, scope?="booking"}` | Returns `{valid, kid, alg, reason?}` |

Stable error codes: `INVALID_ENCODING`, `INVALID_SCOPE`, `INVALID_PAYLOAD`, `EMPTY_PAYLOAD`, `PAYLOAD_TOO_LARGE`, `UNSUPPORTED_ENVELOPE`, `UNSUPPORTED_ALGORITHM`, `SCOPE_MISMATCH`, `UNKNOWN_KEY_ID`, `DECRYPT_FAILED`, `INVALID_PLAINTEXT`, `KEYSTORE_LOCKED`, `KEYSTORE_UNLOCK_FAILED`, `KEYSTORE_CORRUPT`, `PQC_UNAVAILABLE`.

## 4. Honest transport detection & badge states

`_detect_transport()` in `security/routes.py`:
- `local_http`: loopback host (`localhost`, `127.0.0.1`, `::1`), no PQ transport.
- `https`: direct/forwarded HTTPS without a reported PQ group.
- `pq_hybrid`: trusted proxy says HTTPS and `X-TLS-Group` contains `mlkem` (e.g. `X25519MLKEM768`).

`X-Forwarded-Proto` / `X-TLS-Group` are **ignored unless** `SIKA_TRUST_PROXY_HEADERS=1`. Only set it behind a reverse proxy that strips client-supplied copies:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768:X25519:prime256v1;
location / {
    proxy_pass http://127.0.0.1:8060;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-TLS-Group $ssl_curve;
}
```

Badge states in `#benBar`:
- **PQ** (green): `pqc_available=true` and `transport_mode=pq_hybrid`.
- **PQ-APP** (amber): PQC vault/signing available on `local_http` or `https`, no confirmed PQ transport.
- **OFF** (red): PQC unavailable or unauthenticated/other plain HTTP.
- **LOCK**: no session API key yet (frontend local state only).

Local direct uvicorn is honestly **PQ-APP / Localhost HTTP (dev only)** — never green PQ.

## 5. Key management & configuration

Environment (documented in `.env.example`):
- `SIKA_PQC_KEY_PATH`: keyring path (default `data/pqc/keyring.pqc.json`). Created on first security use with owner-only mode `0600` (POSIX) via `O_EXCL`.
- `SIKA_PQC_KEY_PASSPHRASE`: strong random passphrase. When set, keyring is encrypted at rest with Scrypt + AES-256-GCM; missing/wrong passphrase makes `pqc_available=false` (`keystore_locked` / `keystore_unlock_failed`). Local `.env` was configured with a freshly generated random passphrase; never commit `.env`.
- `SIKA_TRUST_PROXY_HEADERS`: keep `0` locally; set `1` only behind the stripping reverse proxy configured above.

`.gitignore` excludes `data/pqc/` and `*.pqc.json`; never commit keyring files.

## 6. Frontend integration

- Markup: `#benPqcBtn` shield pill inserted inside `.ben-chrome` immediately before expand/gear; `#benPqcSheet` dialog near the end of the document (same overlay pattern as `#benPop`).
- CSS: `src/frontend/styles/security.css` (imported by `styles/index.css`) uses existing tokens + `color-mix()` and **zero literal hex colours** / neon glows.
- JS: `src/frontend/js/security.js` (imported by `app.js`) uses `textContent` only, never raw HTML insertion with API strings.
- Vault localStorage keys: plaintext form `sikax7_risk_xray_form`; sealed envelope `sikax7_xray_pqc_v1`.
- `riSaveXrayForm()` in `app.js` refuses to recreate plaintext `sikax7_risk_xray_form` while a sealed envelope exists without plaintext (prevents accidental re-persistence after sealing); unlock dispatches `sikax7-xray-vault-unlocked` to refresh the form state.

## 7. Verification

- `tests/test_pqc_security.py`: HPKE seal/open roundtrip, tamper rejection, scope mismatch, ML-DSA-65 sign/verify + tampered payload/scope, encrypted keystore reload with same kid, locked keystore without passphrase, route auth/status/seal/open/sign/verify/error envelopes, honest transport detection (spoof ignored vs trusted proxy), UI markup/CSS/JS static checks.
- Live smoke after restart: `/api/security/status` on localhost returns `transport_mode=local_http`, `pqc_available=true`, `keystore_encrypted=true`; badge shows `PQ-APP` (amber) with zero console/CSP errors.

## 8. Residual risks / honest limits

- PQ transport badge depends entirely on the terminating proxy's TLS configuration and trusted headers; direct uvicorn is HTTP only and is never marked PQ.
- Browser-side storage/JS remains classical; the vault protects data at rest in `localStorage` and in API transit, not against a compromised live browser session.
- Keyring is a local protected file, not an HSM/KMS; rotation tooling is versioned-envelope-ready but no UI/CLI rotation workflow yet.
- pyca/cryptography/OpenSSL primitives are widely audited, but this application has not undergone an independent third-party security audit; CBOM claims are implementation descriptions, not FIPS certification of the deployment.
- `MLKEM768_X25519` HPKE hybrid support requires a cryptography/OpenSSL build with PQC enabled (verified here on cryptography 51.0.1 + OpenSSL 3.5.9). If unavailable, the service degrades honestly to `pqc_available=false` / badge OFF (module import still requires the declared dependency).
