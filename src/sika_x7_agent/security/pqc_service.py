"""Post-Quantum Cryptography core for sika_x7.

Primitives (via pyca/cryptography + OpenSSL with PQC support):
- Hybrid Key Encapsulation + AEAD: RFC 9180 HPKE using
  MLKEM768_X25519 (X-Wing) + HKDF-SHA256 + AES-256-GCM.
- Digital signatures: FIPS 204 ML-DSA-65 with domain-separated context.
- Keystore at rest: Scrypt + AES-256-GCM when SIKA_PQC_KEY_PASSPHRASE is set.
- Versioned envelopes with key id (kid) for future rotation.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import ssl
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cryptography
from cryptography.exceptions import InvalidSignature, InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.mldsa import (
    MLDSA65PrivateKey,
    MLDSA65PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hpke import (
    AEAD,
    KDF,
    KEM,
    MLKEM768X25519PrivateKey,
    Suite,
)
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

KEM_ALG_ID = "HPKE-MLKEM768-X25519-HKDF_SHA256-AES_256_GCM"
SIG_ALG_ID = "ML-DSA-65"
ENVELOPE_VERSION = 1
MAX_SEAL_BYTES = 64 * 1024
MAX_SIGN_BYTES = 128 * 1024
MAX_SCOPE_LEN = 64

_ALLOWED_SCOPE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-:"
)


class PqcError(Exception):
    """Safe, user-facing PQC error carrying a stable code (never leaks secrets)."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(txt: str, field_name: str) -> bytes:
    try:
        return base64.b64decode(str(txt).encode("ascii"), validate=True)
    except Exception:
        raise PqcError("INVALID_ENCODING", f"Invalid base64 value for {field_name}.", 400) from None


def _validate_scope(scope: str) -> str:
    s = (scope or "default").strip()
    if not s or len(s) > MAX_SCOPE_LEN or not all(ch in _ALLOWED_SCOPE_CHARS for ch in s):
        raise PqcError("INVALID_SCOPE", "Invalid security scope identifier.", 400)
    return s


def canonical_json_bytes(payload: Any) -> bytes:
    """Deterministic UTF-8 JSON bytes for signing and hashing."""
    try:
        return json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise PqcError("INVALID_PAYLOAD", "Payload is not valid canonical JSON.", 400) from None


def _fingerprint_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _derive_keystore_key(passphrase: str, salt: bytes) -> bytes:
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    return kdf.derive(passphrase.encode("utf-8"))


def _encrypt_keystore_bytes(raw: bytes, passphrase: str) -> dict[str, Any]:
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_keystore_key(passphrase, salt)
    aad = b"sika-x7-pqc-keystore-v1"
    ct = AESGCM(key).encrypt(nonce, raw, aad)
    return {
        "encrypted": True,
        "kdf": "scrypt-n32768-r8-p1",
        "aead": "AES-256-GCM",
        "salt_b64": _b64e(salt),
        "nonce_b64": _b64e(nonce),
        "ct_b64": _b64e(ct),
    }


def _decrypt_keystore_bytes(wrapper: dict[str, Any], passphrase: str) -> bytes:
    if not passphrase:
        raise PqcError(
            "KEYSTORE_LOCKED",
            "Server security keystore requires passphrase configuration.",
            503,
        )
    try:
        salt = _b64d(wrapper["salt_b64"], "salt")
        nonce = _b64d(wrapper["nonce_b64"], "nonce")
        ct = _b64d(wrapper["ct_b64"], "ciphertext")
        key = _derive_keystore_key(passphrase, salt)
        return AESGCM(key).decrypt(nonce, ct, b"sika-x7-pqc-keystore-v1")
    except PqcError:
        raise
    except Exception:
        raise PqcError(
            "KEYSTORE_UNLOCK_FAILED",
            "Failed to unlock security keystore.",
            503,
        ) from None


@dataclass(frozen=True)
class _KeyEntry:
    kid: str
    created_at: int
    mlkem_priv: MLKEM768PrivateKey
    x25519_priv: X25519PrivateKey
    hpke_priv: MLKEM768X25519PrivateKey
    mldsa_priv: MLDSA65PrivateKey

    def public_bundle(self) -> dict[str, str]:
        mlkem_pub = self.mlkem_priv.public_key().public_bytes_raw()
        x25519_pub = self.x25519_priv.public_key().public_bytes_raw()
        mldsa_pub = self.mldsa_priv.public_key().public_bytes_raw()
        return {
            "kid": self.kid,
            "kem_alg": KEM_ALG_ID,
            "sig_alg": SIG_ALG_ID,
            "mlkem768_pub_b64": _b64e(mlkem_pub),
            "x25519_pub_b64": _b64e(x25519_pub),
            "mldsa65_pub_b64": _b64e(mldsa_pub),
            "kem_fingerprint": _fingerprint_hex(mlkem_pub + x25519_pub),
            "sig_fingerprint": _fingerprint_hex(mldsa_pub),
        }


class PqcService:
    """Thread-safe PQC keyring, HPKE vault sealing, and ML-DSA-65 signing."""

    def __init__(
        self,
        key_path: Path | None = None,
        passphrase: str | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._key_path = key_path or Path(
            os.getenv("SIKA_PQC_KEY_PATH", "data/pqc/keyring.pqc.json")
        )
        self._passphrase = (
            passphrase
            if passphrase is not None
            else os.getenv("SIKA_PQC_KEY_PASSPHRASE", "")
        )
        self._suite = Suite(
            KEM.MLKEM768_X25519,
            KDF.HKDF_SHA256,
            AEAD.AES_256_GCM,
        )
        self._available = False
        self._unavailable_reason = ""
        self._keystore_encrypted = False
        self._active_kid = ""
        self._keys: dict[str, _KeyEntry] = {}
        self._init_keyring()

    def _build_entry(
        self,
        kid: str,
        created_at: int,
        mlkem_seed: bytes,
        x25519_seed: bytes,
        mldsa_seed: bytes,
    ) -> _KeyEntry:
        mlkem_priv = MLKEM768PrivateKey.from_seed_bytes(mlkem_seed)
        x25519_priv = X25519PrivateKey.from_private_bytes(x25519_seed)
        hpke_priv = MLKEM768X25519PrivateKey(mlkem_priv, x25519_priv)
        mldsa_priv = MLDSA65PrivateKey.from_seed_bytes(mldsa_seed)
        return _KeyEntry(
            kid=kid,
            created_at=created_at,
            mlkem_priv=mlkem_priv,
            x25519_priv=x25519_priv,
            hpke_priv=hpke_priv,
            mldsa_priv=mldsa_priv,
        )

    def _generate_entry(self) -> _KeyEntry:
        mlkem_priv = MLKEM768PrivateKey.generate()
        x25519_priv = X25519PrivateKey.generate()
        mldsa_priv = MLDSA65PrivateKey.generate()
        kid = f"sx7-{secrets.token_hex(4)}"
        return _KeyEntry(
            kid=kid,
            created_at=int(time.time()),
            mlkem_priv=mlkem_priv,
            x25519_priv=x25519_priv,
            hpke_priv=MLKEM768X25519PrivateKey(mlkem_priv, x25519_priv),
            mldsa_priv=mldsa_priv,
        )

    def _serialize_keyring(self) -> bytes:
        entries = {}
        for kid, e in self._keys.items():
            entries[kid] = {
                "created_at": e.created_at,
                "mlkem768_seed_b64": _b64e(e.mlkem_priv.private_bytes_raw()),
                "x25519_seed_b64": _b64e(e.x25519_priv.private_bytes_raw()),
                "mldsa65_seed_b64": _b64e(e.mldsa_priv.private_bytes_raw()),
            }
        return canonical_json_bytes(
            {"v": ENVELOPE_VERSION, "active_kid": self._active_kid, "keys": entries}
        )

    def _save_new_keyring(self) -> None:
        self._key_path.parent.mkdir(parents=True, exist_ok=True)
        raw = self._serialize_keyring()
        if self._passphrase:
            disk_obj: dict[str, Any] = _encrypt_keystore_bytes(raw, self._passphrase)
            self._keystore_encrypted = True
        else:
            disk_obj = {
                "encrypted": False,
                "payload": json.loads(raw.decode("utf-8")),
            }
            self._keystore_encrypted = False

        data = json.dumps(disk_obj, indent=2).encode("utf-8")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(str(self._key_path), flags, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        try:
            os.chmod(self._key_path, 0o600)
        except OSError:
            pass  # Windows ACLs differ

    def _load_keyring(self) -> None:
        try:
            disk_obj = json.loads(self._key_path.read_text(encoding="utf-8"))
        except Exception:
            raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503) from None
        if not isinstance(disk_obj, dict):
            raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503)
        if disk_obj.get("encrypted"):
            raw = _decrypt_keystore_bytes(disk_obj, self._passphrase)
            try:
                doc = json.loads(raw.decode("utf-8"))
            except Exception:
                raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503) from None
            self._keystore_encrypted = True
        else:
            doc = disk_obj.get("payload")
            self._keystore_encrypted = False
        if not isinstance(doc, dict):
            raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503)

        keys: dict[str, _KeyEntry] = {}
        try:
            for kid, item in doc.get("keys", {}).items():
                keys[str(kid)] = self._build_entry(
                    kid=str(kid),
                    created_at=int(item["created_at"]),
                    mlkem_seed=_b64d(item["mlkem768_seed_b64"], "mlkem768_seed"),
                    x25519_seed=_b64d(item["x25519_seed_b64"], "x25519_seed"),
                    mldsa_seed=_b64d(item["mldsa65_seed_b64"], "mldsa65_seed"),
                )
        except PqcError:
            raise
        except Exception:
            raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503) from None
        active = str(doc.get("active_kid", ""))
        if not keys or active not in keys:
            raise PqcError("KEYSTORE_CORRUPT", "Security keyring is invalid.", 503)
        self._keys = keys
        self._active_kid = active

    def _init_keyring(self) -> None:
        with self._lock:
            try:
                if self._key_path.exists():
                    self._load_keyring()
                else:
                    entry = self._generate_entry()
                    self._keys = {entry.kid: entry}
                    self._active_kid = entry.kid
                    self._save_new_keyring()
                self._available = True
            except UnsupportedAlgorithm:
                self._available = False
                self._unavailable_reason = "runtime_missing_pqc"
            except PqcError as exc:
                self._available = False
                self._unavailable_reason = exc.code.lower()
            except Exception:
                self._available = False
                self._unavailable_reason = "keystore_init_failed"

    def _require_available(self) -> _KeyEntry:
        if not self._available or self._active_kid not in self._keys:
            raise PqcError(
                "PQC_UNAVAILABLE",
                "Post-quantum module is unavailable on this server.",
                503,
            )
        return self._keys[self._active_kid]

    @property
    def available(self) -> bool:
        """True when the keyring initialised and an active key exists (no key material)."""
        with self._lock:
            return bool(self._available and self._active_kid in self._keys)

    def status(self, transport_mode: str, tls_group: str = "") -> dict[str, Any]:
        with self._lock:
            pub = (
                self._keys[self._active_kid].public_bundle()
                if self._available and self._active_kid in self._keys
                else None
            )
            return {
                "pqc_available": self._available,
                "reason": None if self._available else self._unavailable_reason,
                "transport_mode": transport_mode,
                "tls_group": tls_group or None,
                "kem_alg": KEM_ALG_ID,
                "sig_alg": SIG_ALG_ID,
                "kid": pub["kid"] if pub else None,
                "kem_fingerprint": pub["kem_fingerprint"] if pub else None,
                "sig_fingerprint": pub["sig_fingerprint"] if pub else None,
                "keystore_encrypted": self._keystore_encrypted,
                "key_count": len(self._keys),
                "openssl_version": ssl.OPENSSL_VERSION,
                "cryptography_version": cryptography.__version__,
            }

    def public_keys(self) -> dict[str, Any]:
        with self._lock:
            entry = self._require_available()
            return {
                "v": ENVELOPE_VERSION,
                "active_kid": entry.kid,
                "keys": [e.public_bundle() for e in self._keys.values()],
            }

    def seal(self, plaintext: bytes, scope: str = "vault") -> dict[str, Any]:
        if not plaintext:
            raise PqcError("EMPTY_PAYLOAD", "Nothing to encrypt.", 400)
        if len(plaintext) > MAX_SEAL_BYTES:
            raise PqcError(
                "PAYLOAD_TOO_LARGE",
                f"Payload exceeds {MAX_SEAL_BYTES // 1024} KB limit.",
                413,
            )
        clean_scope = _validate_scope(scope)
        info = f"sika-x7-pqc-vault-v{ENVELOPE_VERSION}|{clean_scope}".encode()
        with self._lock:
            entry = self._require_available()
            ct = self._suite.encrypt(plaintext, entry.hpke_priv.public_key(), info=info)
            return {
                "v": ENVELOPE_VERSION,
                "alg": KEM_ALG_ID,
                "kid": entry.kid,
                "scope": clean_scope,
                "created_at": int(time.time()),
                "ct_b64": _b64e(ct),
            }

    def open_envelope(self, envelope: dict[str, Any], expected_scope: str) -> bytes:
        if not isinstance(envelope, dict):
            raise PqcError("UNSUPPORTED_ENVELOPE", "Unsupported envelope.", 400)
        try:
            version = int(envelope.get("v", 0))
        except (TypeError, ValueError):
            version = 0
        if version != ENVELOPE_VERSION:
            raise PqcError("UNSUPPORTED_ENVELOPE", "Unsupported envelope version.", 400)
        if envelope.get("alg") != KEM_ALG_ID:
            raise PqcError("UNSUPPORTED_ALGORITHM", "Unsupported envelope algorithm.", 400)
        kid = str(envelope.get("kid", ""))
        scope = _validate_scope(str(envelope.get("scope", "")))
        exp_scope = _validate_scope(expected_scope)
        if scope != exp_scope:
            raise PqcError("SCOPE_MISMATCH", "Envelope scope does not match.", 400)
        ct = _b64d(str(envelope.get("ct_b64", "")), "ct_b64")
        if len(ct) > MAX_SEAL_BYTES + 2048:
            raise PqcError("PAYLOAD_TOO_LARGE", "Envelope exceeds size limit.", 413)
        info = f"sika-x7-pqc-vault-v{ENVELOPE_VERSION}|{scope}".encode()
        with self._lock:
            self._require_available()
            entry = self._keys.get(kid)
            if entry is None:
                raise PqcError("UNKNOWN_KEY_ID", "Encryption key ID not found.", 404)
            try:
                return self._suite.decrypt(ct, entry.hpke_priv, info=info)
            except InvalidTag:
                raise PqcError(
                    "DECRYPT_FAILED",
                    "Ciphertext integrity check failed.",
                    400,
                ) from None

    def sign(self, payload: Any, scope: str = "booking") -> dict[str, Any]:
        clean_scope = _validate_scope(scope)
        data = canonical_json_bytes(payload)
        if len(data) > MAX_SIGN_BYTES:
            raise PqcError("PAYLOAD_TOO_LARGE", "Signed payload exceeds limit.", 413)
        context = f"sika-x7-sig-v{ENVELOPE_VERSION}|{clean_scope}".encode()
        with self._lock:
            entry = self._require_available()
            sig = entry.mldsa_priv.sign(data, context)
            return {
                "v": ENVELOPE_VERSION,
                "alg": SIG_ALG_ID,
                "kid": entry.kid,
                "scope": clean_scope,
                "payload_sha256": hashlib.sha256(data).hexdigest(),
                "sig_b64": _b64e(sig),
            }

    def verify(
        self,
        payload: Any,
        sig_b64: str,
        kid: str,
        scope: str = "booking",
    ) -> dict[str, Any]:
        clean_scope = _validate_scope(scope)
        data = canonical_json_bytes(payload)
        if len(data) > MAX_SIGN_BYTES:
            raise PqcError("PAYLOAD_TOO_LARGE", "Signed payload exceeds limit.", 413)
        sig = _b64d(sig_b64, "sig_b64")
        context = f"sika-x7-sig-v{ENVELOPE_VERSION}|{clean_scope}".encode()
        with self._lock:
            self._require_available()
            entry = self._keys.get(str(kid))
            if entry is None:
                return {
                    "valid": False,
                    "kid": kid,
                    "alg": SIG_ALG_ID,
                    "reason": "unknown_key_id",
                }
            pub: MLDSA65PublicKey = entry.mldsa_priv.public_key()
            try:
                pub.verify(sig, data, context)
                return {
                    "valid": True,
                    "kid": kid,
                    "alg": SIG_ALG_ID,
                    "payload_sha256": hashlib.sha256(data).hexdigest(),
                }
            except InvalidSignature:
                return {
                    "valid": False,
                    "kid": kid,
                    "alg": SIG_ALG_ID,
                    "reason": "invalid_signature",
                }
