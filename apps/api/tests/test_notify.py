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
        self.updates = []

    def __call__(self, method, **params):
        if method == "getMe":
            return {"username": "vektor_test_bot"}
        if method == "sendMessage":
            self.sent.append((params["chat_id"], params["text"]))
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
    assert texts[0] == "Открытых позиций нет."
    assert texts[1].startswith("Итог дня")
    assert texts[2] == "Сигналов пока не было."
    assert "Paper" in texts[3] and "Стратегии" in texts[3]
    assert "/position" in texts[4] and "/today" in texts[4]


def test_entry_and_exit_texts_are_complete():
    from decimal import Decimal as D
    from types import SimpleNamespace

    from vektor.modules.notify import texts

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
    )
    entry = texts.entry(pos, "ru")
    assert "Вход · SOL/USDT" in entry and "Демо-счёт Bybit" in entry and "Стоп 68.2 · Цель 73.9" in entry
    assert "Риск 0.50 USDT" in entry and "Volatility Breakout" in entry
    out = texts.exit_(pos, "ru")
    assert "цель достигнута" in out and "+0.88 USDT" in out and "(+1.8 R)" in out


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
