import pytest
from sqlalchemy import select

from tests.conftest import register
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.bot import service as bot_service
from vektor.modules.identity.models import User
from vektor.modules.notify import service
from vektor.modules.notify.models import Notification, TelegramLink


class FakeTelegram:
    def __init__(self):
        self.sent = []
        self.markup = []
        self.updates = []

    def __call__(self, method, **params):
        if method == "getMe":
            return {"username": "vektor_test_bot"}
        if method == "sendMessage":
            self.sent.append((params["chat_id"], params["text"]))
            if "reply_markup" in params:
                self.markup.append(params["reply_markup"])
            return {}
        if method == "getUpdates":
            out, self.updates = self.updates, []
            return out
        raise AssertionError(method)


@pytest.fixture
def tg(monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "123456:test-token-test-token-test-token-x")
    monkeypatch.setattr(service, "call", fake)
    return fake


def msg(update_id, chat_id, text):
    return {
        "update_id": update_id,
        "message": {"chat": {"id": chat_id, "type": "private"}, "from": {"username": "vlad"}, "text": text},
    }


def test_not_configured_is_honest(client):
    register(client)
    assert client.get("/api/telegram").json() == {"configured": False, "linked": False, "username": None}
    r = client.post("/api/telegram/link-code")
    assert r.status_code == 503 and r.json()["error"]["code"] == "telegram_not_configured"


def test_link_with_one_time_code_then_commands(client, tg):
    uid = register(client).json()["id"]
    code = client.post("/api/telegram/link-code").json()
    assert code["bot_username"] == "vektor_test_bot" and len(code["code"]) == 8
    tg.updates = [msg(1, 555, "/status"), msg(2, 555, f"/start {code['code']}")]
    with new_session() as db:
        service.poll_once(db)
    assert "not linked" in tg.sent[0][1] and "verknüpft" in tg.sent[1][1]
    assert client.get("/api/telegram").json()["linked"] is True
    # the code works only once
    tg.updates = [msg(3, 777, f"/start {code['code']}")]
    with new_session() as db:
        service.poll_once(db)
        assert "invalid" in tg.sent[-1][1]
        tg.updates = [msg(4, 555, "/balance"), msg(5, 555, "/pause")]
        service.poll_once(db)
        assert "Kapital" in tg.sent[-2][1] and "pausiert" in tg.sent[-1][1]
        bot, _ = bot_service.get_or_create(db, db.get(User, uid).id)
        assert bot.status == "PAUSED"
        # offset stored: the same updates are not handled again
        assert service.poll_once(db) == 0


def test_bot_events_become_notifications_and_are_sent(client, tg):
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        db.add(TelegramLink(owner_id=owner, chat_id=999))
        bot, _ = bot_service.get_or_create(db, owner)
        bot_service.set_status(db, bot, "start")
        db.commit()
    while queue.run_one():
        pass
    assert any(chat == 999 and "start" in text for chat, text in tg.sent)
    with new_session() as db:
        n = db.scalars(select(Notification)).one()
        assert n.kind == "status" and n.telegram_sent_at is not None
    assert client.get("/api/notifications").json()[0]["telegram"] == "sent"


def test_group_chats_are_ignored(tg):
    tg.updates = [{"update_id": 1, "message": {"chat": {"id": -5, "type": "group"}, "text": "/stop"}}]
    with new_session() as db:
        service.poll_once(db)
    assert tg.sent == []


def test_daily_report(client, tg):
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        db.add(TelegramLink(owner_id=owner, chat_id=42))
        bot_service.get_or_create(db, owner)
        db.commit()
        bot_service.daily_report_job(db, Job(kind="notify.daily_report", payload={}))
        db.commit()
    while queue.run_one():
        pass
    assert any("Tagesbilanz" in text for _, text in tg.sent)


def test_webhook_left_by_another_program_is_removed(tg):
    state = {"webhook": True}
    real = tg.__call__

    def call(method, **params):
        if method == "getUpdates" and state["webhook"]:
            raise RuntimeError("telegram getUpdates: Conflict: can't use getUpdates method while webhook is active")
        if method == "deleteWebhook":
            state["webhook"] = False
            return True
        return real(method, **params)

    service.call = call
    with new_session() as db:
        assert service.poll_once(db) == 0
    assert state["webhook"] is False


def test_commands_speak_the_users_language_and_cover_positions_today_signals(client, tg):
    uid = register(client, interface_locale="ru").json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        db.add(TelegramLink(owner_id=owner, chat_id=321))
        db.commit()
    tg.updates = [
        msg(1, 321, "/position"),
        msg(2, 321, "/today"),
        msg(3, 321, "/signals"),
        msg(4, 321, "/status"),
        msg(5, 321, "/help"),
    ]
    with new_session() as db:
        service.poll_once(db)
    texts = [text for chat, text in tg.sent if chat == 321]
    assert "Открытых позиций нет." in texts[0]
    assert "<b>Итог дня</b>" in texts[1]
    assert "Сигналов пока не было." in texts[2]
    assert "Paper" in texts[3] and "Стратегии" in texts[3]
    assert "/position" in texts[4] and "/stats" in texts[4]


def test_entry_and_exit_texts_are_formatted_cards():
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal as D
    from types import SimpleNamespace

    from vektor.modules.notify import texts

    opened = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    pos = SimpleNamespace(
        symbol="SOL/USDT",
        mode="demo",
        qty=D("0.2370"),
        entry_price=D("70.10"),
        stop=D("68.20"),
        take=D("73.90"),
        initial_risk=D("0.5012"),
        strategy_id="volatility_breakout",
        pnl=D("0.88"),
        exit_reason="take_profit",
        exit_price=D("73.91"),
        opened_at=opened,
        closed_at=opened + timedelta(hours=6, minutes=15),
    )
    entry = texts.entry(pos, "ru")
    assert entry.startswith("🟢 <b>Покупка · SOL/USDT</b>\n<i>Демо-счёт Bybit · Volatility Breakout</i>\n<pre>")
    assert "Стоп   68.2  −2.7 %" in entry and "Цель   73.9  +5.4 %" in entry
    assert "Риск   0.50 USDT" in entry and "Объём  0.237 SOL" in entry
    out = texts.exit_(pos, "ru", capital=D("100.88"))
    assert out.startswith("✅ <b>Прибыль +0.88 USDT · SOL/USDT</b>\n<i>цель достигнута · +1.8 R</i>")
    assert "В сделке  6 ч 15 мин" in out and "Капитал   100.88 USDT" in out and "+5.4 %" in out
    pos.pnl, pos.exit_reason, pos.exit_price = D("-0.50"), "stop_loss", D("68.19")
    assert texts.exit_(pos, "de").startswith("🔻 <b>Verlust −0.50 USDT · SOL/USDT</b>\n<i>Stop ausgelöst · −1.0 R</i>")
    pos.pnl = D("0")
    assert texts.exit_(pos, "en").startswith("⚪ <b>Break-even 0.00 USDT")


def test_values_are_escaped_and_bad_markup_still_arrives(tg):
    from vektor.modules.notify import texts

    assert "&lt;b&gt;" in texts.error_msg("en", "bad <b> value")
    real = tg.__call__

    def picky(method, **params):
        if method == "sendMessage" and params.get("parse_mode") == "HTML":
            raise RuntimeError("telegram sendMessage: Bad Request: can't parse entities")
        return real(method, **params)

    service.call = picky
    service.send_html(5, "<b>Hi</b> &amp; bye")
    assert tg.sent[-1] == (5, "Hi & bye")


def test_keyboard_buttons_work_like_commands(client, tg):
    uid = register(client, interface_locale="ru").json()["id"]
    with new_session() as db:
        db.add(TelegramLink(owner_id=db.get(User, uid).id, chat_id=11))
        db.commit()
    tg.updates = [msg(1, 11, "📊 Статистика"), msg(2, 11, "💼 Позиции")]
    with new_session() as db:
        service.poll_once(db)
    sent = [text for chat, text in tg.sent if chat == 11]
    assert "<b>Статистика</b>" in sent[0] and "Закрытых сделок пока нет." in sent[0]
    assert "Открытых позиций нет." in sent[1]
    assert tg.markup[-1]["keyboard"][0][0]["text"] == "📊 Статистика"


def test_stats_card_matches_the_dashboard_numbers(client, tg):
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal as D

    from vektor.modules.bot.models import Position

    uid = register(client, interface_locale="ru").json()["id"]
    now = datetime.now(UTC)
    with new_session() as db:
        owner = db.get(User, uid).id
        _, account = bot_service.get_or_create(db, owner)
        for i, pnl in enumerate(("0.90", "-0.45", "1.20")):
            db.add(
                Position(
                    owner_id=owner,
                    mode="demo",
                    status="closed",
                    exchange="bybit",
                    symbol="SOL/USDT",
                    strategy_id="volatility_breakout",
                    strategy_version="1",
                    client_order_id=f"c{i}",
                    qty=D("0.2"),
                    entry_price=D("70"),
                    entry_fee=D("0"),
                    stop=D("68"),
                    take=D("74"),
                    initial_risk=D("0.5"),
                    opened_at=now - timedelta(hours=10 - i),
                    checked_until=now,
                    closed_at=now - timedelta(hours=9 - i),
                    pnl=D(pnl),
                    exit_price=D("72"),
                    exit_fee=D("0"),
                    exit_reason="take_profit",
                )
            )
        account.cash = D("101.65")
        db.commit()
        text = service.command_reply(db, owner, "/stats")
    assert "Сделок         3" in text and "В плюсе        2/3 · 67 %" in text
    assert "Profit factor  4.67" in text and "Лучшая         +1.20 USDT" in text and "Худшая         −0.45 USDT" in text
    assert "Капитал по сделкам" in text and "<code>" in text


def test_bot_profile_is_replaced_and_left_alone_once_correct():
    from vektor.modules.notify import profile

    store = {
        "name": {"": "DealHunterBot"},
        "description": {"": "Deal Hunter …", "uk": "Deal Hunter uk"},
        "short": {"": "Schnäppchen"},
        "commands": {
            ("default", ""): [{"command": "invoices", "description": "x"}],
            ("all_private_chats", ""): [{"command": "x", "description": "y"}],
        },
        "menu": {"type": "web_app", "web_app": {"url": "https://old.example/app"}},  # another project's app
    }
    writes = []

    def call(method, **kw):
        lang = kw.get("language_code", "")
        scope = (kw.get("scope") or {}).get("type", "default")
        if method.startswith("set") or method.startswith("delete"):
            writes.append(method)
        if method == "getMyName":
            return {"name": store["name"].get(lang, "")}
        if method == "setMyName":
            store["name"][lang] = kw["name"]
        elif method == "getMyDescription":
            return {"description": store["description"].get(lang, "")}
        elif method == "setMyDescription":
            store["description"][lang] = kw["description"]
        elif method == "getMyShortDescription":
            return {"short_description": store["short"].get(lang, "")}
        elif method == "setMyShortDescription":
            store["short"][lang] = kw["short_description"]
        elif method == "getMyCommands":
            return store["commands"].get((scope, lang), [])
        elif method == "setMyCommands":
            store["commands"][(scope, lang)] = kw["commands"]
        elif method == "deleteMyCommands":
            store["commands"].pop((scope, lang), None)
        elif method == "getChatMenuButton":
            return store["menu"]
        elif method == "setChatMenuButton":
            store["menu"] = kw["menu_button"]
        return True

    changed = profile.sync_profile(call)
    assert "name" in changed and "menu_button" in changed and "description:uk" in changed
    assert store["name"][""] == "VEKTOR" and store["description"]["uk"] == ""
    assert store["menu"] == profile.menu_button() and store["menu"]["web_app"]["url"].endswith("/tg")
    assert [c["command"] for c in store["commands"][("default", "ru")]][:3] == ["status", "position", "stats"]
    assert ("all_private_chats", "") not in store["commands"]
    writes.clear()
    assert profile.sync_profile(call) == [] and writes == []


def test_server_gap_and_stop_are_reported(client, tg):
    from datetime import UTC, datetime, timedelta

    from vektor.jobs import worker
    from vektor.modules.admin.models import Heartbeat

    uid = register(client, interface_locale="ru").json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        db.add(TelegramLink(owner_id=owner, chat_id=77))
        bot, _ = bot_service.get_or_create(db, owner)
        bot.status = "RUNNING"
        db.add(Heartbeat(name="worker", beat_at=datetime.now(UTC) - timedelta(hours=3), info={}))
        db.commit()
    worker.lifecycle_notice("start")
    while queue.run_one():
        pass
    assert any("снова на связи" in text and "180 мин" in text for chat, text in tg.sent if chat == 77)
    worker.lifecycle_notice("stop")
    assert any("останавливается" in text for chat, text in tg.sent if chat == 77)
