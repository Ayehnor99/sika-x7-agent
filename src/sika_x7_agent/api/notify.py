"""Optional outbound notifications (Telegram/Discord). Secrets stay in env."""
from __future__ import annotations

import json
import urllib.request
from urllib.parse import urlparse

from ..config import AppSettings


class Notifier:
    def __init__(self, settings: AppSettings):
        self.telegram_token = (
            settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else ""
        )
        self.telegram_chat_id = settings.telegram_chat_id or ""
        raw_discord = (
            settings.discord_webhook_url.get_secret_value()
            if settings.discord_webhook_url
            else ""
        )
        parsed = urlparse(raw_discord)
        self.discord_url = (
            raw_discord
            if parsed.scheme == "https"
            and (parsed.hostname or "").lower() in ("discord.com", "discordapp.com")
            else ""
        )

    def send(self, text: str) -> bool:
        ok = False
        msg = text[:1900]
        if self.telegram_token and self.telegram_chat_id:
            try:
                url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
                data = json.dumps({"chat_id": self.telegram_chat_id, "text": msg}).encode()
                req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10):  # nosec B310
                    ok = True
            except Exception:  # noqa: BLE001 - notification failure must not break trading
                pass
        if self.discord_url:
            try:
                data = json.dumps({"content": f"```\n{msg}\n```"}).encode()
                req = urllib.request.Request(
                    self.discord_url, data=data, headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=10):  # nosec B310
                    ok = True
            except Exception:  # noqa: BLE001
                pass
        return ok
