"""Rotatable dashboard access key.

A key generated from the dashboard replaces ``SIKA_API_KEY``. Only SHA-256
digests are stored. Setting a different ``SIKA_API_KEY`` discards the generated
key, which is how a lost key is recovered.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import threading
from pathlib import Path

log = logging.getLogger(__name__)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AccessKey:
    def __init__(self, key: str, *, configured: str = "", path: Path | None = None) -> None:
        """``configured`` is the operator-set key ("" when auto-generated)."""
        self._path = path
        self._base = _digest(configured) if configured else ""
        self._current = _digest(key)
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            base, current = str(data["replaces"]), str(data["sha256"])
            if base == self._base:
                self._current = current
            else:
                # SIKA_API_KEY changed: it wins, and the old generated key stays dead.
                self._path.unlink()
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("generated access key unreadable (%s); using SIKA_API_KEY", type(e).__name__)

    def matches(self, candidate: str) -> bool:
        return bool(candidate) and secrets.compare_digest(_digest(candidate), self._current)

    def rotate(self) -> str:
        """Create, persist and activate a new key. Raises OSError if it cannot be saved."""
        key = secrets.token_urlsafe(32)
        with self._lock:
            digest = _digest(key)
            if self._path is not None:
                tmp = self._path.with_name(self._path.name + ".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump({"replaces": self._base, "sha256": digest}, fh)
                os.replace(tmp, self._path)
            self._current = digest
        return key
