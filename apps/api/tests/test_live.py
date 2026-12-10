import uuid
from datetime import UTC, datetime, timedelta

from tests.conftest import register
from tests.test_research import fake_evaluate
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.modules.notify import live, service


def test_snapshot_shows_progress_time_left_and_paper_needs(client):
    register(client, interface_locale="ru")
    run_id = uuid.uuid4()
    now = datetime.now(UTC)
    with new_session() as db:
        for i, sym in enumerate(("BTC/USDT", "ETH/USDT", "SOL/USDT")):
            ev = fake_evaluate(db, run_id, sym, "donchian_trend")
            ev.created_at = now - timedelta(minutes=4 - 2 * i)  # one item every 2 minutes
        queue.enqueue(db, "research.evaluate", {"run": str(run_id), "todo": [["BNB/USDT", "breakout"]] * 5})
        db.commit()
        text = live.snapshot(db, "ru", now + timedelta(minutes=10), now)
    assert "Пересчёт стратегий" in text and "3/8" in text and "Breakout BNB" in text
    assert "≈ 10 мин" in text  # 5 items left at 2 minutes each
    assert "живое до" in text


def test_only_the_admin_gets_the_live_message(client, monkeypatch):
    sent = []
    monkeypatch.setattr(service, "send_html", lambda chat, text, **kw: sent.append(("html", text)))
    monkeypatch.setattr(service, "call", lambda method, **kw: sent.append((method, kw)) or {"message_id": 7})
    admin = register(client, interface_locale="ru").json()["id"]
    client.post("/api/auth/logout")
    with new_session() as db:
        live.start(db, uuid.UUID(admin), 111, "ru")
        live.start(db, uuid.uuid4(), 222, "ru")
    assert sent[0][0] == "sendMessage" and 111 in live._active
    assert sent[1] == ("html", live.TEXT["ru"]["admin"]) and 222 not in live._active
    last = service.keyboard("ru", admin=True)["keyboard"][-1][0]
    assert last["text"] == "⚙️ Live" and last["web_app"]["url"].endswith("/tg?next=/work")
    assert all("web_app" not in b for row in service.keyboard("ru")["keyboard"] for b in row)


def test_dashboard_data_is_for_the_admin_only(client):
    register(client)
    client.get("/api/bot")  # creates the bot
    r = client.get("/api/admin/live")
    from vektor.modules.research import selector

    need = {"signals": selector.FORWARD_MIN, "days": selector.FORWARD_MIN_DAYS}
    assert r.status_code == 200 and r.json()["need"] == need
    assert r.json()["research"] is None and r.json()["bot"]["mode"] == "paper"
    assert r.json()["bots"][0]["own"] is True and r.json()["bots"][0]["positions"] == []
    client.post("/api/auth/logout")
    register(client, email="max@example.org", name="Max")
    assert client.get("/api/admin/live").status_code == 403
