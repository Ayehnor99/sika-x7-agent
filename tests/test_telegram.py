"""Offline tests for the read-only SIKA Telegram copilot."""
from __future__ import annotations

import io
import json
import urllib.error
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from sika_x7_agent.cli import main as cli_main
from sika_x7_agent.config import AppSettings
from sika_x7_agent.judge.agent import Judge
from sika_x7_agent.judge.chat import ChatSession
from sika_x7_agent.telegram_bot import (
    DEFAULT_INTERVAL,
    DEFAULT_SYMBOL,
    LANGUAGE_ENGLISH,
    LANGUAGE_PIDGIN,
    PROMPT_FLOW,
    PROMPT_NEWS,
    PROMPT_RSI,
    PROMPT_SMC,
    TelegramAPIError,
    TelegramBot,
    TelegramClient,
    build_telegram_bot,
    build_telegram_messages,
    format_telegram_html,
    language_keyboard,
    normalize_chart_symbol,
    normalize_interval,
    normalize_language,
    parse_allowed_chat_ids,
    split_telegram_text,
)
from tests.test_api import build_service

CHAT = "1001"


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self._payload = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._payload


class FakeTelegramClient:
    def __init__(self, *, send_errors: list[Exception | None] | None = None) -> None:
        self.sent: list[tuple[str, str, str | None]] = []
        self.markups: list[dict | None] = []
        self.actions: list[tuple[str, str]] = []
        self.updates: list[list[dict]] = []
        self.poll_calls: list[tuple[int | None, int]] = []
        self.send_errors = list(send_errors or [])

    def get_me(self) -> dict:
        return {"id": 8715, "is_bot": True, "username": "sika_test_bot"}

    def get_updates(self, *, offset: int | None = None, timeout: int = 25) -> list[dict]:
        self.poll_calls.append((offset, timeout))
        return self.updates.pop(0) if self.updates else []

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        *,
        parse_mode: str | None = None,
        reply_markup: dict | None = None,
    ) -> dict:
        if self.send_errors:
            err = self.send_errors.pop(0)
            if err is not None:
                raise err
        self.sent.append((str(chat_id), text, parse_mode))
        self.markups.append(reply_markup)
        return {"message_id": len(self.sent)}

    def send_chat_action(self, chat_id: str | int, action: str = "typing") -> bool:
        self.actions.append((str(chat_id), action))
        return True


def _update(
    update_id: int,
    text: str | None = "hello",
    *,
    chat_id: int = 1001,
    is_bot: bool = False,
    **message_extra: object,
) -> dict:
    message: dict = {
        "message_id": update_id,
        "chat": {"id": chat_id, "type": "private"},
        "from": {"id": chat_id, "is_bot": is_bot, "first_name": "Tester"},
    }
    if text is not None:
        message["text"] = text
    message.update(message_extra)
    return {"update_id": update_id, "message": message}


def _make_bot(
    *,
    client: FakeTelegramClient | None = None,
    allowed: tuple[str, ...] = (CHAT,),
    reply: str = "SIKA test reply.",
    session: ChatSession | None = None,
) -> tuple[TelegramBot, FakeTelegramClient]:
    svc = build_service(chat_reply=reply)
    svc.scan()
    fake = client or FakeTelegramClient()
    bot = TelegramBot(
        service=svc,
        client=fake,
        allowed_chat_ids=allowed,
        market_data=None,
        session=session,
        poll_timeout=0,
    )
    return bot, fake


# -- config/parse/format helpers -------------------------------------------


def test_parse_and_normalize_helpers():
    assert parse_allowed_chat_ids("5476253649, -100123; @name, nope") == {
        "5476253649",
        "-100123",
    }
    assert parse_allowed_chat_ids(None) == set()
    assert parse_allowed_chat_ids("   ") == set()

    assert normalize_chart_symbol("sol") == "SOLUSDT"
    assert normalize_chart_symbol("SOL/USDT:USDT") == "SOLUSDT"
    assert normalize_chart_symbol("btc-usdt") == "BTCUSDT"
    assert normalize_chart_symbol("1000PEPE") == "1000PEPEUSDT"
    assert normalize_chart_symbol("SOL/USDC") is None
    assert normalize_chart_symbol("USDT") is None
    assert normalize_chart_symbol("bad sym!") is None
    assert normalize_chart_symbol(None) is None

    assert normalize_interval("1h") == "1h"
    assert normalize_interval("4H") == "4h"
    assert normalize_interval("15M") == "15m"
    assert normalize_interval("1m") == "1m"
    assert normalize_interval("1M") == "1M"
    assert normalize_interval("8h") is None
    assert normalize_interval("") is None

    assert normalize_language("English") == LANGUAGE_ENGLISH
    assert normalize_language("pidgin") == LANGUAGE_PIDGIN
    assert normalize_language("Ghanaian Pidgin") == LANGUAGE_PIDGIN
    assert normalize_language("pcm") == LANGUAGE_PIDGIN
    assert normalize_language("fr") is None
    assert normalize_language(None) is None
    kb = language_keyboard()
    assert kb["keyboard"] == [[{"text": "Pidgin"}, {"text": "English"}]]
    assert kb["resize_keyboard"] is True and kb["is_persistent"] is True


def test_formatting_escapes_html_converts_markdown_and_chunks():
    out = format_telegram_html("<script>alert(1)</script> **bold** `code` & more")
    assert out == (
        "&lt;script&gt;alert(1)&lt;/script&gt; <b>bold</b> <code>code</code> &amp; more"
    )
    blocked = format_telegram_html("```py\nx < 1 && y\n```")
    assert "<pre>x &lt; 1 &amp;&amp; y\n</pre>" in blocked
    assert "<script>" not in format_telegram_html("<script>x</script>")

    short = build_telegram_messages("**hello** <world>")
    assert short == [("<b>hello</b> &lt;world&gt;", "HTML")]
    assert split_telegram_text("   ") == []
    chunks = split_telegram_text("word " * 2000)
    assert len(chunks) > 1 and all(0 < len(c) <= 3800 for c in chunks)

    # Escaping can exceed Telegram's limit: fall back to plain chunks.
    amp = build_telegram_messages("&" * 3800)
    assert amp and all(mode is None for _, mode in amp)
    assert all(len(body) <= 4096 for body, _ in amp)
    assert "".join(body for body, _ in amp) == "&" * 3800


# -- Telegram HTTP client (stdlib) -----------------------------------------


def test_telegram_client_errors_never_contain_token():
    secret = "12345:SUPER_SECRET_TOKEN"
    captured: list[object] = []

    def bad_opener(req, timeout=None):
        captured.append(req.full_url)
        raise RuntimeError(f"boom {req.full_url}")

    client = TelegramClient(secret, opener=bad_opener)
    with pytest.raises(TelegramAPIError) as exc:
        client.get_me()
    assert "SUPER_SECRET_TOKEN" not in str(exc.value)
    assert "RuntimeError" in str(exc.value)
    assert captured and captured[0].endswith("/getMe")


def test_telegram_client_get_updates_send_and_429_retry():
    secret = "123:TOKEN"
    calls: list[tuple[str, dict, float]] = []
    responses: list[object] = []
    sleeps: list[float] = []

    def opener(req, timeout=None):
        payload = json.loads(req.data)
        calls.append((req.full_url, payload, float(timeout or 0)))
        action = responses.pop(0)
        if isinstance(action, Exception):
            raise action
        return FakeResponse(action)

    client = TelegramClient(secret, opener=opener, sleep=sleeps.append)
    responses.append({"ok": True, "result": [{"update_id": 5, "message": {}}]})
    updates = client.get_updates(offset=5, timeout=12)
    assert updates == [{"update_id": 5, "message": {}}]
    url, payload, timeout = calls[0]
    assert url.endswith("/getUpdates")
    assert payload == {"timeout": 12, "allowed_updates": ["message"], "offset": 5}
    assert timeout == 22.0

    http_err = urllib.error.HTTPError(
        f"https://api.telegram.org/bot{secret}/sendMessage",
        429,
        "Too Many Requests",
        None,  # type: ignore[arg-type]
        io.BytesIO(
            json.dumps(
                {
                    "ok": False,
                    "error_code": 429,
                    "description": "Too Many Requests",
                    "parameters": {"retry_after": 2},
                }
            ).encode()
        ),
    )
    responses.extend(
        [http_err, {"ok": True, "result": {"message_id": 9}}]
    )
    res = client.send_message("1001", "<b>hi</b>", parse_mode="HTML")
    assert res == {"message_id": 9}
    assert sleeps == [2.0]
    send_url, send_payload, _ = calls[1]
    assert send_url.endswith("/sendMessage") and "TOKEN" not in str(res)
    assert send_payload == {
        "chat_id": "1001",
        "text": "<b>hi</b>",
        "disable_web_page_preview": True,
        "parse_mode": "HTML",
    }

    responses.append({"ok": False, "error_code": 400, "description": "Bad Request"})
    with pytest.raises(TelegramAPIError) as exc:
        client.send_message("1001", "x")
    assert exc.value.code == 400 and "Bad Request" in str(exc.value)
    assert "TOKEN" not in str(exc.value)

    responses.append({"ok": True, "result": True})
    assert client.send_chat_action("1001") is True
    responses.append({"ok": False, "error_code": 400, "description": "no"})
    assert client.send_chat_action("1001") is None

    responses.append({"ok": True, "result": {"message_id": 10}})
    assert client.send_message("1001", "pick", reply_markup=language_keyboard()) == {
        "message_id": 10
    }
    _, markup_payload, _ = calls[-1]
    assert markup_payload["reply_markup"] == language_keyboard()


# -- bot authorization, commands, chart context ----------------------------


def test_bot_ignores_unauthorized_bots_and_non_text_updates():
    bot, fake = _make_bot()
    assert bot.handle_update(_update(1, "hi", chat_id=9999)) is False
    assert bot.handle_update(_update(2, "hi", is_bot=True)) is False
    assert bot.handle_update({"update_id": 3, "edited_message": {"text": "x"}}) is False
    assert fake.sent == [] and fake.actions == []
    assert bot.session.history() == []

    assert bot.handle_update(_update(4, None, photo=[{"file_id": "x"}])) is True
    assert len(fake.sent) == 1
    assert "only read text messages" in fake.sent[0][1]
    assert bot.session.history() == []

    assert bot.handle_update(_update(5, "   ")) is True
    assert len(fake.sent) == 2
    assert "only read text messages" in fake.sent[1][1]


def test_help_chart_tf_status_clear_reset_commands():
    bot, fake = _make_bot()
    svc = bot.service
    assert bot.chart_for(CHAT) == {"symbol": DEFAULT_SYMBOL, "interval": DEFAULT_INTERVAL}

    bot.handle_update(_update(1, "/help@sika_test_bot"))
    help_msg = fake.sent[-1][1]
    assert "read-only chart copilot" in help_msg
    assert "BTCUSDT" in help_msg and "4h" in help_msg
    assert "/chart SYMBOL [TF]" in help_msg
    assert fake.sent[-1][2] == "HTML"

    bot.handle_update(_update(2, "/chart sol 15m"))
    assert bot.chart_for(CHAT) == {"symbol": "SOLUSDT", "interval": "15m"}
    assert "SOLUSDT" in fake.sent[-1][1] and "15m" in fake.sent[-1][1]
    audits = [a for a in svc.ledger.list_audit(limit=50) if a["event"] == "telegram_chart"]
    assert json.loads(audits[0]["payload_json"]) == {"symbol": "SOLUSDT", "interval": "15m"}

    bot.handle_update(_update(3, "/chart"))
    assert "Active chart: <b>SOLUSDT</b> · <code>15m</code>" in fake.sent[-1][1]

    before = len(fake.sent)
    bot.handle_update(_update(4, "/chart BAD!"))
    assert len(fake.sent) == before + 1
    assert "Invalid symbol" in fake.sent[-1][1]
    bot.handle_update(_update(5, "/chart DOGEUSDT 8h"))
    assert "Invalid timeframe" in fake.sent[-1][1]
    assert bot.chart_for(CHAT) == {"symbol": "SOLUSDT", "interval": "15m"}

    bot.handle_update(_update(6, "/chart 1h"))
    assert "looks like a timeframe" in fake.sent[-1][1]
    assert bot.chart_for(CHAT) == {"symbol": "SOLUSDT", "interval": "15m"}

    bot.handle_update(_update(7, "/tf 1H"))
    assert bot.chart_for(CHAT)["interval"] == "1h"
    assert "Timeframe set to <code>1h</code>" in fake.sent[-1][1]
    bot.handle_update(_update(8, "/tf"))
    assert "Active timeframe: <code>1h</code>" in fake.sent[-1][1]
    bot.handle_update(_update(9, "/tf 9h"))
    assert "Invalid timeframe" in fake.sent[-1][1]
    assert bot.chart_for(CHAT)["interval"] == "1h"

    bot.handle_update(_update(10, "/status"))
    status = fake.sent[-1][1]
    assert "SOLUSDT" in status and "1h" in status
    assert "test" in status and "paper" in status and "read-only" in status

    bot.session.send("hello")
    assert len(bot.session.history()) == 2
    bot.handle_update(_update(11, "/clear"))
    assert bot.session.history() == []
    assert bot.chart_for(CHAT) == {"symbol": "SOLUSDT", "interval": "1h"}
    assert "history cleared" in fake.sent[-1][1]

    bot.session.send("hello again")
    bot.handle_update(_update(12, "/reset"))
    assert bot.session.history() == []
    assert bot.chart_for(CHAT) == {"symbol": "BTCUSDT", "interval": "4h"}
    assert "Reset done" in fake.sent[-1][1]

    bot.handle_update(_update(13, "/nope"))
    assert "Unknown command" in fake.sent[-1][1]


def test_plain_chat_and_shortcuts_use_dedicated_telegram_session():
    bot, fake = _make_bot(reply="**Discount** zone, watching `45200`.")
    svc = bot.service

    assert bot.handle_update(_update(1, "What is on my chart?")) is True
    assert fake.actions == [(CHAT, "typing")]
    assert len(fake.sent) == 1
    chat_id, body, mode = fake.sent[0]
    assert chat_id == CHAT and mode == "HTML"
    assert body.startswith("📊 <b>BTCUSDT</b> · <code>4h</code>")
    assert "<b>Discount</b> zone, watching <code>45200</code>." in body
    history = bot.session.history()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["text"] == "What is on my chart?"
    assert history[0]["chart_symbol"] == "BTCUSDT"
    assert history[0]["interval"] == "4h"
    # Web/UI chat history remains separate.
    assert svc.chat_session.history() == []
    audits = [a for a in svc.ledger.list_audit(limit=50) if a["event"] == "chat"]
    payload = json.loads(audits[0]["payload_json"])
    assert payload["channel"] == "telegram"
    assert payload["chart_symbol"] == "BTCUSDT" and payload["interval"] == "4h"

    bot.handle_update(_update(2, "/chart SOLUSDT 1h"))
    for idx, (cmd, prompt) in enumerate(
        (("/smc", PROMPT_SMC), ("/rsi", PROMPT_RSI), ("/flow", PROMPT_FLOW)), start=3
    ):
        bot.handle_update(_update(idx, cmd))
        latest = bot.session.history()
        users = [m for m in latest if m["role"] == "user"]
        assert users[-1]["text"] == prompt
        assert latest[-1]["role"] == "assistant"
        assert fake.sent[-1][1].startswith("📊 <b>SOLUSDT</b> · <code>1h</code>")
    assert len(fake.sent) == 5


def test_judge_chat_language_directive():
    captured: list[str] = []

    class DummyAgent:
        def run_sync(self, prompt: str, **_kwargs: object) -> SimpleNamespace:
            captured.append(prompt)
            return SimpleNamespace(
                output="ok",
                usage=SimpleNamespace(input_tokens=1, output_tokens=1, requests=1),
                new_messages=lambda: [],
            )

    judge = Judge(model_spec="test")
    judge._chat_agent = lambda spec: DummyAgent()  # type: ignore[method-assign]
    run = judge.chat("Explain the chart.", chart_symbol="SOLUSDT", language="pidgin")
    assert run.reply.reply == "ok"
    assert "Ghanaian Trader Pidgin" in captured[-1]
    assert "Never use Nigerian Pidgin ('don', 'wahala', 'abeg', 'na')" in captured[-1]
    judge.chat("Explain the chart.", language="english")
    assert "REPLY LANGUAGE: clear, concise English." in captured[-1]
    assert "Ghanaian Trader Pidgin" not in captured[-1]
    judge.chat("Explain the chart.")
    assert "REPLY LANGUAGE:" not in captured[-1]
    with pytest.raises(ValueError, match="unsupported language"):
        judge.chat("Explain.", language="klingon")


def test_language_buttons_switch_language_per_chat_and_steer_replies():
    bot, fake = _make_bot(reply="Chart dey clean.", allowed=("1001", "2002"))
    bot.handle_update(_update(1, "/start"))
    assert fake.markups[-1] == language_keyboard()
    assert [b["text"] for row in fake.markups[-1]["keyboard"] for b in row] == [
        "Pidgin",
        "English",
    ]
    assert bot.language_for(CHAT) == "english"
    assert bot.language_for("2002") == "english"

    calls: list[tuple[str, dict]] = []
    original_chat = bot.service.chat

    def spy(message: str, **kwargs: object) -> dict:
        calls.append((message, dict(kwargs)))
        return original_chat(message, **kwargs)

    bot.service.chat = spy  # type: ignore[method-assign]

    bot.handle_update(_update(2, "Pidgin"))
    assert bot.language_for(CHAT) == "pidgin"
    assert bot.language_for("2002") == "english"
    assert bot.session.history() == []
    assert "Language set to <b>Pidgin</b>" in fake.sent[-1][1]
    assert fake.markups[-1] == language_keyboard()
    audits = [
        a for a in bot.service.ledger.list_audit(limit=50) if a["event"] == "telegram_language"
    ]
    assert json.loads(audits[-1]["payload_json"]) == {"language": "pidgin"}

    bot.handle_update(_update(3, "Explain my chart."))
    assert calls[-1][0] == "Explain my chart."
    assert calls[-1][1]["language"] == "pidgin"
    users = [m for m in bot.session.history() if m["role"] == "user"]
    assert users[-1]["text"] == "Explain my chart."  # logged text stays unchanged
    chat_audit = [
        a for a in bot.service.ledger.list_audit(limit=50) if a["event"] == "chat"
    ][-1]
    payload = json.loads(chat_audit["payload_json"])
    assert payload["channel"] == "telegram" and payload["language"] == "pidgin"

    bot.handle_update(_update(4, "Explain ETH.", chat_id=2002))
    assert calls[-1][1]["language"] == "english"

    bot.handle_update(_update(5, "English"))
    assert bot.language_for(CHAT) == "english"
    assert "Language set to <b>English</b>" in fake.sent[-1][1]

    bot.handle_update(_update(6, "/language pidgin"))
    assert bot.language_for(CHAT) == "pidgin"
    bot.handle_update(_update(7, "/language klingon"))
    assert "Usage:" in fake.sent[-1][1]
    assert bot.language_for(CHAT) == "pidgin"


def test_news_shortcut_and_symbol_override():
    bot, fake = _make_bot(reply="Catalyst brief.")
    bot.handle_update(_update(1, "/help"))
    assert "/news" in fake.sent[-1][1] and "fundamental news" in fake.sent[-1][1]

    bot.handle_update(_update(2, "/chart SOLUSDT 1h"))
    bot.handle_update(_update(3, "/news"))
    users = [m for m in bot.session.history() if m["role"] == "user"]
    assert users[-1]["text"] == PROMPT_NEWS
    assert users[-1]["chart_symbol"] == "SOLUSDT" and users[-1]["interval"] == "1h"
    assert fake.sent[-1][1].startswith("📊 <b>SOLUSDT</b> · <code>1h</code>")

    # /news SYMBOL asks about that coin without changing the active chart.
    bot.handle_update(_update(4, "/news eth"))
    users = [m for m in bot.session.history() if m["role"] == "user"]
    assert users[-1]["text"] == PROMPT_NEWS.replace("chart symbol", "ETHUSDT")
    assert users[-1]["chart_symbol"] == "ETHUSDT"
    assert bot.chart_for(CHAT) == {"symbol": "SOLUSDT", "interval": "1h"}
    assert fake.sent[-1][1].startswith("📊 <b>ETHUSDT</b> · <code>1h</code>")

    hlen = len(bot.session.history())
    bot.handle_update(_update(5, "/news BAD!"))
    assert "Invalid symbol" in fake.sent[-1][1]
    bot.handle_update(_update(6, "/news BTC ETH"))
    assert "Usage:" in fake.sent[-1][1] and "/news [SYMBOL]" in fake.sent[-1][1]
    assert len(bot.session.history()) == hlen


def test_bot_rejects_long_or_empty_messages_without_llm_call():
    svc = build_service(chat_reply="should not run")
    svc.scan()
    fake = FakeTelegramClient()
    session = ChatSession(svc.judge, max_turns=2, max_message_chars=80)
    bot = TelegramBot(
        service=svc,
        client=fake,
        allowed_chat_ids=[CHAT],
        market_data=None,
        session=session,
        poll_timeout=0,
    )
    bot.handle_update(_update(1, "x" * 81))
    assert "Message too long (81 chars). Limit is 80 chars." in fake.sent[-1][1]
    assert session.history() == []
    audits = [a for a in svc.ledger.list_audit(limit=50) if a["event"] == "chat"]
    assert audits == []


def test_bot_handles_sika_failure_and_html_fallback_sanitized(caplog):
    bot, fake = _make_bot()
    svc = bot.service

    def boom(*_args, **_kwargs):
        raise RuntimeError("provider said SECRET-TOKEN https://api.telegram.org/botSECRET-TOKEN/x")

    original_chat = svc.chat
    svc.chat = boom  # type: ignore[method-assign]
    with caplog.at_level("WARNING"):
        bot.handle_update(_update(1, "hello"))
    assert "temporarily unavailable" in fake.sent[-1][1]
    assert "SECRET-TOKEN" not in fake.sent[-1][1]
    assert "SECRET-TOKEN" not in caplog.text
    svc.chat = original_chat  # type: ignore[method-assign]

    # Telegram 400 on HTML formatting retries the same content as plain text.
    bad_client = FakeTelegramClient(
        send_errors=[TelegramAPIError("sendMessage", code=400, description="Bad Request: entities")]
    )
    bot2, _ = _make_bot(client=bad_client)
    bot2.handle_update(_update(1, "/help"))
    assert len(bad_client.sent) == 1
    _, body, mode = bad_client.sent[0]
    assert mode is None and "read-only chart copilot" in body
    assert "<b>" not in body and "</" not in body


def test_bot_status_and_messages_never_expose_bot_token():
    svc = build_service(chat_reply="ok")
    svc.scan()
    svc.settings = AppSettings(
        telegram_bot_token=SecretStr("123:SECRET_BOT_TOKEN"),
        telegram_chat_id=CHAT,
        judge_model="test",
    )
    fake = FakeTelegramClient()
    bot = TelegramBot(
        service=svc, client=fake, allowed_chat_ids=[CHAT], market_data=None, poll_timeout=0
    )
    bot.handle_update(_update(1, "/status"))
    history_text = json.dumps(fake.sent)
    assert "SECRET_BOT_TOKEN" not in history_text
    assert "SECRET_BOT_TOKEN" not in json.dumps(svc.ledger.list_audit(limit=20))


# -- polling / factory / CLI ------------------------------------------------


def test_multiple_allowed_chats_have_isolated_history_and_chart_state():
    bot, fake = _make_bot(allowed=("1001", "2002"))
    bot.handle_update(_update(1, "/chart ETHUSDT 1h", chat_id=2002))
    bot.handle_update(_update(2, "question from chat one", chat_id=1001))
    bot.handle_update(_update(3, "question from chat two", chat_id=2002))

    assert bot.chart_for(1001) == {"symbol": "BTCUSDT", "interval": "4h"}
    assert bot.chart_for(2002) == {"symbol": "ETHUSDT", "interval": "1h"}
    one = bot.session_for(1001).history()
    two = bot.session_for(2002).history()
    assert [m["text"] for m in one if m["role"] == "user"] == ["question from chat one"]
    assert [m["text"] for m in two if m["role"] == "user"] == ["question from chat two"]
    assert one is not two
    assert all(chat == "1001" for chat, _, _ in fake.sent[-2:-1])
    bot.handle_update(_update(4, "/clear", chat_id=1001))
    assert bot.session_for(1001).history() == []
    assert len(bot.session_for(2002).history()) == 2


def test_poll_once_advances_offset_and_skips_malformed_updates():
    bot, fake = _make_bot()
    fake.updates.append(
        [
            _update(10, "/chart SOLUSDT 1h"),
            {"update_id": 11},
            {"no_update_id": True},
            _update(12, "Second question"),
        ]
    )
    assert bot.poll_once() == 3
    assert fake.poll_calls == [(None, 0)]
    assert bot._offset == 13  # noqa: SLF001 - verify protocol offset
    bot.poll_once()
    assert fake.poll_calls[-1] == (13, 0)
    assert len(fake.sent) == 2
    assert "SOLUSDT" in fake.sent[0][1]

    fake.updates.append([_update(20, "/help", chat_id=9999)])
    assert bot.poll_once() == 1
    assert bot._offset == 21
    assert len(fake.sent) == 2


def test_build_telegram_bot_factory_requires_token_and_numeric_chat(caplog):
    svc = build_service()
    fake = FakeTelegramClient()
    settings = AppSettings(
        db_path=":memory:",
        judge_model="test",
        telegram_bot_token=SecretStr("123:TOKEN-XYZ"),
        telegram_chat_id="1001, 1002",
    )
    bot = build_telegram_bot(svc, settings, client=fake)
    assert bot is not None
    assert bot.allowed_chat_ids == {"1001", "1002"}
    assert bot.service is svc

    assert build_telegram_bot(svc, AppSettings(db_path=":memory:", judge_model="test")) is None
    partial = AppSettings(
        db_path=":memory:",
        judge_model="test",
        telegram_bot_token=SecretStr("123:TOKEN-XYZ"),
        telegram_chat_id="@not_numeric",
    )
    with caplog.at_level("WARNING"):
        assert build_telegram_bot(svc, partial, client=fake) is None
    assert "TOKEN-XYZ" not in caplog.text
    assert "telegram disabled" in caplog.text


def test_cli_exposes_serve_and_telegram_commands(capsys, monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as exc_info:
        cli_main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "serve" in out and "telegram" in out

    monkeypatch.setenv("SIKA_ENV_FILE", str(tmp_path / "missing.env"))
    for name in (
        "SIKA_TELEGRAM_BOT_TOKEN",
        "SIKA_TELEGRAM_CHAT_ID",
        "SIKA_MODE",
        "SIKA_DB",
        "SIKA_JUDGE_MODEL",
        "SIKA_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc_info:
        cli_main(["telegram"])
    assert exc_info.value.code == 2
    assert "SIKA_TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_telegram_voice_note_transcribes_and_replies_with_voice():
    import io
    import wave

    from sika_x7_agent.voice import SpeechAudio

    class VoiceClient(FakeTelegramClient):
        def __init__(self):
            super().__init__()
            self.downloads = []
            self.voices = []
            self.names = []

        def get_file(self, file_id: str) -> str:
            assert file_id == "V1"
            return "voice/file_1.oga"

        def download_file(self, file_path: str, *, max_bytes: int = 10_000_000) -> bytes:
            self.downloads.append((file_path, max_bytes))
            return b"OggS" + b"\x00" * 80

        def send_voice(self, chat_id, ogg_bytes, *, duration=None, caption=None):
            self.voices.append((str(chat_id), ogg_bytes, duration))
            return {"message_id": 77}

        def set_my_name(self, name: str):
            self.names.append(name)
            return True

    class FakeVoice:
        stt_configured = True
        tts_configured = True

        def __init__(self):
            self.transcribe_calls = []
            self.synth_calls = []

        async def transcribe(self, audio: bytes, ctype: str) -> str:
            self.transcribe_calls.append((audio, ctype))
            return "How BTC dey?"

        def script_for(self, reply, **kwargs):
            return "Bitcoin dey strong for four hour.", "hype"

        async def synthesize_personal(self, reply, mood, **kwargs):
            self.synth_calls.append((reply, mood, kwargs))
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(b"\x00\x00" * 12000)
            return SpeechAudio(data=buf.getvalue(), mime="audio/wav")

    client = VoiceClient()
    bot, fake = _make_bot(client=client, reply="**BTC** dey stable.")
    voice = FakeVoice()
    bot.service.voice = voice  # type: ignore[assignment]
    ok = bot.handle_update(
        _update(
            21,
            None,
            voice={"file_id": "V1", "mime_type": "audio/ogg", "file_size": 1200, "duration": 2},
        )
    )
    assert ok is True
    assert client.downloads and client.downloads[0][0] == "voice/file_1.oga"
    assert voice.transcribe_calls
    audio_sent, ctype = voice.transcribe_calls[-1]
    assert audio_sent.startswith(b"OggS") and ctype == "audio/ogg"
    assert len(fake.sent) == 1
    body = fake.sent[0][1]
    assert "Heard:" in body and "How BTC dey?" in body and "BTC" in body
    assert voice.synth_calls
    synth_kwargs = voice.synth_calls[0][2]
    assert synth_kwargs["language_mode"] == "gh_english"
    assert len(client.voices) == 1
    cid, ogg, duration = client.voices[0]
    assert cid == CHAT and ogg[:4] == b"OggS" and duration == 1
    assert client.names == []  # setMyName happens on run_forever, not per-message


def test_telegram_voice_transcription_failure_is_friendly():
    from sika_x7_agent.voice import VoiceError

    class VoiceClient(FakeTelegramClient):
        def get_file(self, file_id: str) -> str:
            return "voice/file.oga"

        def download_file(self, file_path: str, *, max_bytes: int = 10_000_000) -> bytes:
            return b"OggS" + b"\x00" * 10

    class BadVoice:
        stt_configured = True
        tts_configured = False

        async def transcribe(self, audio: bytes, ctype: str) -> str:
            raise VoiceError("empty_transcript")

    bot, fake = _make_bot(client=VoiceClient())
    bot.service.voice = BadVoice()  # type: ignore[assignment]
    bot.handle_update(_update(1, None, voice={"file_id": "V1", "mime_type": "audio/ogg"}))
    assert "didn't catch" in fake.sent[-1][1]
    assert fake.sent[-1][1]


def test_telegram_all_coins_aliases_and_spike_command():
    import time

    bot, fake = _make_bot()
    bot.handle_update(_update(1, "/coins"))
    msg = fake.sent[-1][1]
    assert "Coins" in msg and "BTC" in msg and "SOL" in msg and "DOGE" in msg

    bot._all_coins_cache = (time.time(), ["BTCUSDT", "1000PEPEUSDT", "HOMEUSDT"])
    assert bot.resolve_chart_symbol("PEPE") == ("1000PEPEUSDT", "ok")
    assert bot.resolve_chart_symbol("pepeusdt") == ("1000PEPEUSDT", "ok")
    bot.handle_update(_update(2, "/chart pepe 1h"))
    assert bot.chart_for(CHAT) == {"symbol": "1000PEPEUSDT", "interval": "1h"}

    answer = {
        "available": True,
        "engine": "third_eye_v1",
        "ts": "2026-12-21 06:00:00 UTC",
        "scanned": 42,
        "candidates": 50,
        "spikes": [
            {
                "coin": "HOME", "symbol": "HOMEUSDT", "price": 0.005563,
                "move5m": 12.3, "move15m": 20.0, "move1h": 82.4,
                "volRatio": 4.2, "direction": "SURGE",
            }
        ],
    }
    bot.service.third_eye_scan = lambda **kwargs: answer  # type: ignore[method-assign]
    bot.handle_update(_update(3, "/spike home"))
    body = fake.sent[-1][1]
    assert "3rd Eye" in body and "HOME" in body and "+82.40%" in body and "vol×4.2" in body

    bot.handle_update(_update(4, "/help"))
    assert "btc_lord" in fake.sent[-1][1]
    assert "/spike" in fake.sent[-1][1] and "/coins" in fake.sent[-1][1]


def test_telegram_client_send_voice_multipart_and_set_name():
    calls = []

    def opener(req, timeout=15.0):
        calls.append((req.full_url, dict(req.header_items()), req.data))
        return FakeResponse({"ok": True, "result": {"message_id": 77}})

    client = TelegramClient("TOKEN", opener=opener)
    assert client.set_my_name("btc_lord") == {"message_id": 77}
    assert calls[0][0].endswith("/setMyName")
    assert b"btc_lord" in calls[0][2]

    res = client.send_voice("1001", b"OggSvoice", duration=3)
    assert res == {"message_id": 77}
    url, headers, data = calls[-1]
    assert url.endswith("/sendVoice")
    ctype = [v for k, v in headers.items() if k.lower() == "content-type"][0]
    assert "multipart/form-data; boundary=" in ctype
    assert b'name="voice"; filename="sika_voice.ogg"' in data
    assert b"OggSvoice" in data and b'name="duration"' in data
    assert "TOKEN" not in str(res)


def test_telegram_bot_name_constant_is_btc_lord():
    from sika_x7_agent.telegram_bot import BOT_NAME

    assert BOT_NAME == "btc_lord"
