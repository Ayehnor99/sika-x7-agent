"""Post-quantum security service + route tests (HPKE RFC 9180, ML-DSA-65)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.security.pqc_service import PqcError, PqcService
from tests.test_api import API_KEY, auth_headers, build_service


def test_hpke_seal_open_roundtrip(tmp_path: Path):
    svc = PqcService(key_path=tmp_path / "ring.json", passphrase="test-strong-passphrase")
    st = svc.status("local_http")
    assert st["pqc_available"] is True
    assert st["keystore_encrypted"] is True
    assert st["kem_alg"].startswith("HPKE-MLKEM768-X25519")
    assert st["sig_alg"] == "ML-DSA-65"
    assert st["kid"] and st["kid"].startswith("sx7-")
    assert (tmp_path / "ring.json").stat().st_mode & 0o077 == 0

    secret = b'{"BTC": 5000, "ETH": -2000}'
    env = svc.seal(secret, scope="xray")
    assert env["alg"].startswith("HPKE-MLKEM768-X25519")
    assert svc.open_envelope(env, expected_scope="xray") == secret


def test_hpke_rejects_tamper_and_wrong_scope(tmp_path: Path):
    svc = PqcService(key_path=tmp_path / "ring.json", passphrase="")
    env = svc.seal(b"secret", scope="xray")

    with pytest.raises(PqcError) as exc:
        svc.open_envelope(env, expected_scope="notes")
    assert exc.value.code == "SCOPE_MISMATCH"

    tampered = dict(env, ct_b64="A" + env["ct_b64"][1:])
    with pytest.raises(PqcError):
        svc.open_envelope(tampered, expected_scope="xray")

    with pytest.raises(PqcError) as bad_alg:
        svc.open_envelope(dict(env, alg="not-an-alg"), expected_scope="xray")
    assert bad_alg.value.code == "UNSUPPORTED_ALGORITHM"


def test_mldsa65_sign_and_verify(tmp_path: Path):
    svc = PqcService(key_path=tmp_path / "ring.json", passphrase="pw")
    payload = {"code": "SX7-TEST01", "symbol": "BTCUSDT", "tf": "4h"}
    sig = svc.sign(payload, scope="booking")
    assert sig["alg"] == "ML-DSA-65" and sig["sig_b64"]

    ok = svc.verify(payload, sig["sig_b64"], sig["kid"], scope="booking")
    assert ok["valid"] is True

    bad_payload = dict(payload, symbol="ETHUSDT")
    assert svc.verify(bad_payload, sig["sig_b64"], sig["kid"], scope="booking")["valid"] is False
    assert svc.verify(payload, sig["sig_b64"], sig["kid"], scope="other")["valid"] is False
    assert svc.verify(payload, sig["sig_b64"], "sx7-unknown", scope="booking")["valid"] is False


def test_keystore_reloads_with_same_kid(tmp_path: Path):
    kp = tmp_path / "ring.json"
    s1 = PqcService(key_path=kp, passphrase="pw")
    env = s1.seal(b"persist-me", scope="vault")
    s2 = PqcService(key_path=kp, passphrase="pw")
    assert s2.status("http")["kid"] == s1.status("http")["kid"]
    assert s2.open_envelope(env, expected_scope="vault") == b"persist-me"


def test_keystore_requires_passphrase_when_encrypted(tmp_path: Path):
    kp = tmp_path / "ring.json"
    PqcService(key_path=kp, passphrase="pw")
    locked = PqcService(key_path=kp, passphrase="")
    st = locked.status("local_http")
    assert st["pqc_available"] is False
    assert st["reason"] == "keystore_locked"


def test_security_routes_auth_status_and_roundtrip(tmp_path: Path):
    svc = PqcService(key_path=tmp_path / "ring.json", passphrase="pw")
    app = create_app(build_service(), api_key=API_KEY, pqc_service=svc)
    with TestClient(app, base_url="http://127.0.0.1:8060") as c:
        assert c.get("/api/security/status").status_code == 401
        assert c.get("/api/security/status", headers=auth_headers("wrong")).status_code == 401

        st = c.get("/api/security/status", headers=auth_headers())
        assert st.status_code == 200
        body = st.json()
        assert body["pqc_available"] is True
        assert body["transport_mode"] == "local_http"
        assert body["keystore_encrypted"] is True

        pubs = c.get("/api/security/public-keys", headers=auth_headers())
        assert pubs.status_code == 200
        pbody = pubs.json()
        assert pbody["keys"][0]["kid"] == body["kid"]
        assert "mlkem768_pub_b64" in pbody["keys"][0]
        assert "mldsa65_pub_b64" in pbody["keys"][0]

        sealed = c.post(
            "/api/security/vault/seal",
            json={"plaintext": '{"BTC": 123}', "scope": "xray"},
            headers=auth_headers(),
        )
        assert sealed.status_code == 200
        env = sealed.json()
        opened = c.post(
            "/api/security/vault/open",
            json={"envelope": env, "expected_scope": "xray"},
            headers=auth_headers(),
        )
        assert opened.status_code == 200
        assert opened.json()["plaintext"] == '{"BTC": 123}'

        payload = {"code": "SX7-ABC123", "symbol": "BTCUSDT"}
        signed = c.post(
            "/api/security/sign",
            json={"payload": payload, "scope": "booking"},
            headers=auth_headers(),
        )
        assert signed.status_code == 200
        sig = signed.json()
        verified = c.post(
            "/api/security/verify",
            json={
                "payload": payload,
                "sig_b64": sig["sig_b64"],
                "kid": sig["kid"],
                "scope": "booking",
            },
            headers=auth_headers(),
        )
        assert verified.status_code == 200 and verified.json()["valid"] is True

        # Safe error envelope for PqcError (e.g. scope mismatch / invalid encoding).
        bad = c.post(
            "/api/security/vault/open",
            json={"envelope": env, "expected_scope": "notes"},
            headers=auth_headers(),
        )
        assert bad.status_code == 400
        assert bad.json()["code"] == "SCOPE_MISMATCH"
        assert "message" in bad.json()
        bad_sig = c.post(
            "/api/security/verify",
            json={"payload": payload, "sig_b64": "!!!not-base64!!!", "kid": sig["kid"], "scope": "booking"},
            headers=auth_headers(),
        )
        assert bad_sig.status_code == 400 and bad_sig.json()["code"] == "INVALID_ENCODING"


def test_security_transport_detection_is_honest(monkeypatch, tmp_path: Path):
    svc = PqcService(key_path=tmp_path / "ring.json", passphrase="")
    app = create_app(build_service(), api_key=API_KEY, pqc_service=svc)
    with TestClient(app, base_url="http://127.0.0.1:8060") as c:
        # Spoofed proxy headers are ignored unless explicitly trusted.
        spoofed = c.get(
            "/api/security/status",
            headers={
                **auth_headers(),
                "X-Forwarded-Proto": "https",
                "X-TLS-Group": "X25519MLKEM768",
            },
        )
        assert spoofed.json()["transport_mode"] == "local_http"
        assert spoofed.json()["tls_group"] is None

        monkeypatch.setenv("SIKA_TRUST_PROXY_HEADERS", "1")
        trusted = c.get(
            "/api/security/status",
            headers={
                **auth_headers(),
                "X-Forwarded-Proto": "https",
                "X-TLS-Group": "X25519MLKEM768",
            },
        )
        body = trusted.json()
        assert body["transport_mode"] == "pq_hybrid"
        assert body["tls_group"] == "X25519MLKEM768"

        monkeypatch.setenv("SIKA_TRUST_PROXY_HEADERS", "0")


def test_pqc_ui_markup_css_and_module_wired():
    from sika_x7_agent.api.app import UI_HTML_PATH
    from tests.ui_source import JS_DIR, STYLES_DIR, js_text

    html = UI_HTML_PATH.read_text(encoding="utf-8")
    for token in (
        'id="benPqcBtn"',
        'id="benPqcLbl"',
        'aria-controls="benPqcSheet"',
        'id="benPqcSheet"',
        'id="benPqcRows"',
        'id="bpqLockXray"',
        'id="bpqUnlockXray"',
        'id="bpqCopyPub"',
    ):
        assert token in html, token
    css_all = (STYLES_DIR / "components.css").read_text(encoding="utf-8")
    assert ".ben-pqc-pill" in css_all and ".ben-pqc-sheet" in css_all
    # PQC rules were the last module in components.css; no literal hex colours there.
    import re

    pqc_css = css_all.split("/* security.css */")[-1]
    assert ".ben-pqc-pill" in pqc_css
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", pqc_css)
    sec_js = (JS_DIR / "security.js").read_text(encoding="utf-8")
    assert "innerHTML" not in sec_js
    assert "/api/security/status" in sec_js
    assert "/api/security/vault/seal" in sec_js
    assert "/api/security/vault/open" in sec_js
    assert "sikax7_xray_pqc_v1" in sec_js
    assert "sikax7_xray_pqc_v1" in js_text()
