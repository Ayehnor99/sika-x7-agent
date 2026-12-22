"""CLI entry point for sika-x7-agent."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from .api.app import create_app
from .config import AppSettings
from .error_safety import install_redacting_filter
from .market_data import MarketData
from .orchestrator import AgentService
from .telegram_bot import build_telegram_bot, parse_allowed_chat_ids


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sika-x7", description="SIKA-X7 JEV trading agent")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="run a 4H radar scan only (no LLM, no orders)")
    p_scan.add_argument("--now-ms", type=int, default=None)
    p_scan.add_argument("--json", action="store_true", help="full JSON output")

    p_cycle = sub.add_parser("cycle", help="run scan → Judge → Verify → Execute")
    p_cycle.add_argument("--auto-execute", action="store_true")
    p_cycle.add_argument("--now-ms", type=int, default=None)
    p_cycle.add_argument("--json", action="store_true")

    sub.add_parser("status", help="show compact agent status")
    sub.add_parser("init", help="create the SQLite ledger and exit")
    sub.add_parser("reflect", help="turn proven pattern stats into lessons")

    p_serve = sub.add_parser("serve", help="run the FastAPI control plane")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--allow-public", action="store_true")
    p_serve.add_argument(
        "--insecure-public",
        action="store_true",
        help="explicitly allow non-loopback plaintext HTTP (not recommended)",
    )
    sub.add_parser("telegram", help="run the read-only SIKA Telegram copilot (long polling)")

    args = parser.parse_args(argv)
    settings = AppSettings.from_env()

    if args.cmd == "serve":
        host = args.host or settings.host
        port = args.port or settings.port
        if host not in ("127.0.0.1", "localhost", "::1"):
            if not args.allow_public:
                parser.error("refusing non-loopback bind without --allow-public")
            tls_terminated = (os.environ.get("SIKA_TLS_TERMINATED", "0") or "0").lower() in (
                "1", "true", "yes", "on",
            )
            if not tls_terminated and not args.insecure_public:
                parser.error(
                    "refusing non-loopback plaintext HTTP; terminate TLS at a reverse "
                    "proxy and set SIKA_TLS_TERMINATED=1 (or pass --insecure-public)"
                )
        import uvicorn

        service = AgentService.from_settings(settings)
        try:
            key, generated = settings.generated_api_key()
            app = create_app(service, api_key=key)
            if generated:
                key_path = Path(
                    os.environ.get("SIKA_KEY_FILE", "~/.sika-x7/api_key")
                ).expanduser()
                key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                key_path.write_text(key, encoding="utf-8")
                key_path.chmod(0o600)
                fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
                print(
                    f"SIKA_API_KEY not set; generated key written to {key_path} "
                    f"(mode 600, fingerprint {fingerprint})",
                    file=sys.stderr,
                )
            bot = None
            try:
                bot = build_telegram_bot(
                    service, settings, market_data=getattr(app.state, "market_data", None)
                )
            except Exception as e:  # noqa: BLE001 - Telegram must not break the server
                logging.getLogger(__name__).warning("telegram disabled: %s", type(e).__name__)
            if bot is not None:
                logging.basicConfig(
                    level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                )
                bot.start_in_background()
            logging.basicConfig(
                level=logging.INFO,
                format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            )
            install_redacting_filter()
            try:
                uvicorn.run(app, host=host, port=port, log_level="info", log_config=None)
            finally:
                if bot is not None:
                    bot.stop()
        finally:
            service.close()
        return

    if args.cmd == "telegram":
        if not settings.telegram_bot_token or not parse_allowed_chat_ids(settings.telegram_chat_id):
            parser.error(
                "SIKA_TELEGRAM_BOT_TOKEN and numeric SIKA_TELEGRAM_CHAT_ID are required for telegram"
            )
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        install_redacting_filter()
        service = AgentService.from_settings(settings)
        try:
            client = service.perception.client
            md_obj = MarketData(client) if hasattr(client, "request") else None  # type: ignore[arg-type]
            bot = build_telegram_bot(service, settings, market_data=md_obj)
            if bot is None:
                parser.error("telegram configuration invalid")
            try:
                bot.run_forever()
            except KeyboardInterrupt:
                bot.stop()
        finally:
            service.close()
        return

    service = AgentService.from_settings(settings)
    try:
        if args.cmd == "init":
            _print(
                {
                    "db": settings.db_path,
                    "journal_mode": service.ledger.journal_mode(),
                    "audit_chain_ok": service.ledger.verify_audit_chain(),
                }
            )
        elif args.cmd == "status":
            _print(service.status(now_ms=args.now_ms if hasattr(args, "now_ms") else None))
        elif args.cmd == "scan":
            state = service.scan(now_ms=args.now_ms)
            out = {"scan": state, "candidates": [c.model_dump() for c in service.perception.candidates()]}
            _print(out if args.json else {"regime": state["btc_state"].get("regime"), "features": state["features_count"], "candidates": out["candidates"]})
        elif args.cmd == "cycle":
            out = service.run_cycle(now_ms=args.now_ms, auto_execute=args.auto_execute)
            _print(out if args.json else {
                "scan": out["scan"],
                "exits": len(out["exits"]),
                "decisions": [
                    {"symbol": d["symbol"], "status": d["status"], "action": d["verdict"]["action"]}
                    for d in out["decisions"]
                ],
                "new_lessons": len(out["new_lessons"]),
            })
        elif args.cmd == "reflect":
            _print({"lessons": [lesson.model_dump() for lesson in service.reflector.reflect()]})
    finally:
        service.close()


if __name__ == "__main__":
    main()
