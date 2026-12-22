"""FastAPI routes for the post-quantum security service.

Uses the app's existing X-API-Key auth dependency (constant-time compare) and
registers a PqcError handler so failures stay in the repo's safe JSON format.
"""
from __future__ import annotations

import ipaddress
import os
import threading
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .pqc_service import PqcError, PqcService


def _detect_transport(request: Request) -> tuple[str, str]:
    """Honest transport detection.

    Only trusts X-Forwarded-Proto / X-TLS-Group when SIKA_TRUST_PROXY_HEADERS=1
    (set strictly behind a reverse proxy that strips client-supplied headers).
    """
    trust_proxy = os.getenv("SIKA_TRUST_PROXY_HEADERS", "0") == "1"
    scheme = request.url.scheme.lower()
    tls_group = ""

    if trust_proxy:
        fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        if fwd_proto in ("http", "https"):
            scheme = fwd_proto
        raw_group = (request.headers.get("x-tls-group") or "").strip()
        if raw_group and len(raw_group) <= 48 and all(c.isalnum() or c in "-_" for c in raw_group):
            tls_group = raw_group

    if scheme == "https":
        group_l = tls_group.lower()
        if "mlkem" in group_l or "ml-kem" in group_l:
            return "pq_hybrid", tls_group
        return "https", tls_group

    host = (request.url.hostname or "").lower()
    is_local = host in ("localhost", "127.0.0.1", "::1")
    if not is_local:
        try:
            is_local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            pass
    return ("local_http" if is_local else "http"), ""


class SealRequest(BaseModel):
    plaintext: str = Field(..., min_length=1, max_length=65536)
    scope: str = Field(default="xray", max_length=64)


class OpenRequest(BaseModel):
    envelope: dict[str, Any]
    expected_scope: str = Field(default="xray", max_length=64)


class SignRequest(BaseModel):
    payload: dict[str, Any]
    scope: str = Field(default="booking", max_length=64)


class VerifyRequest(BaseModel):
    payload: dict[str, Any]
    sig_b64: str = Field(..., min_length=1, max_length=12000)
    kid: str = Field(..., min_length=1, max_length=48)
    scope: str = Field(default="booking", max_length=64)


def register_security_routes(
    app: FastAPI,
    auth: Callable[..., Any],
    pqc_service: PqcService | None = None,
) -> None:
    holder: dict[str, Any] = {"svc": pqc_service}
    lock = threading.Lock()

    def get_pqc() -> PqcService:
        with lock:
            if holder["svc"] is None:
                holder["svc"] = PqcService()
            return holder["svc"]

    @app.exception_handler(PqcError)
    async def _pqc_error_handler(request: Request, exc: PqcError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.code, "code": exc.code, "message": exc.message},
        )

    router = APIRouter(prefix="/api/security", tags=["security"])

    @router.get("/status")
    def security_status(request: Request, _: None = Depends(auth)) -> dict[str, Any]:
        mode, group = _detect_transport(request)
        return get_pqc().status(transport_mode=mode, tls_group=group)

    @router.get("/public-keys")
    def security_public_keys(_: None = Depends(auth)) -> dict[str, Any]:
        return get_pqc().public_keys()

    @router.post("/vault/seal")
    def vault_seal(body: SealRequest, _: None = Depends(auth)) -> dict[str, Any]:
        return get_pqc().seal(body.plaintext.encode("utf-8"), scope=body.scope)

    @router.post("/vault/open")
    def vault_open(body: OpenRequest, _: None = Depends(auth)) -> dict[str, Any]:
        raw = get_pqc().open_envelope(body.envelope, expected_scope=body.expected_scope)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise PqcError("INVALID_PLAINTEXT", "Decrypted payload is not UTF-8 text.", 400) from None
        return {"plaintext": text, "scope": body.expected_scope}

    @router.post("/sign")
    def security_sign(body: SignRequest, _: None = Depends(auth)) -> dict[str, Any]:
        return get_pqc().sign(body.payload, scope=body.scope)

    @router.post("/verify")
    def security_verify(body: VerifyRequest, _: None = Depends(auth)) -> dict[str, Any]:
        return get_pqc().verify(body.payload, body.sig_b64, body.kid, scope=body.scope)

    app.include_router(router)
