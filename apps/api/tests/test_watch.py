from decimal import Decimal

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.marketdata import service as market
from vektor.modules.notify.models import Notification
from vektor.modules.watch import service
from vektor.modules.watch.models import PriceAlert


def _known(monkeypatch):
    monkeypatch.setattr(market, "is_spot_usdt", lambda ex, s: s in ("BTC/USDT", "PEPE/USDT"))
    monkeypatch.setattr(market, "client", lambda *a: object())


def test_favorites_are_kept_per_user(client, monkeypatch):
    _known(monkeypatch)
    register(client)
    assert client.post("/api/me/favorites", json={"symbol": "PEPE/USDT"}).json() == ["PEPE/USDT"]
    assert client.post("/api/me/favorites", json={"symbol": "BTC/USDT"}).json() == ["BTC/USDT", "PEPE/USDT"]
    assert client.post("/api/me/favorites", json={"symbol": "PEPE/USDT"}).status_code == 200  # twice is fine
    assert client.post("/api/me/favorites", json={"symbol": "NOPE/USDT"}).status_code == 404
    assert client.delete("/api/me/favorites?symbol=PEPE/USDT").json() == ["BTC/USDT"]


def test_an_alert_fires_once_and_tells_the_user(client, monkeypatch):
    _known(monkeypatch)
    register(client)
    a = client.post("/api/me/alerts", json={"symbol": "BTC/USDT", "direction": "below", "price": "50000"})
    assert a.status_code == 201
    client.post("/api/me/alerts", json={"symbol": "BTC/USDT", "direction": "above", "price": "60000"})
    with new_session() as db:
        assert service.check(db, {"BTC/USDT": 52000.0}) == 0
        assert service.check(db, {"BTC/USDT": 49999.5}) == 1
        assert service.check(db, {"BTC/USDT": 48000.0}) == 0  # already fired
        db.commit()
        fired = db.scalars(select(PriceAlert).where(PriceAlert.triggered_at.is_not(None))).one()
        assert fired.direction == "below" and fired.triggered_price == Decimal("49999.5")
        texts = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "alert"))]
        assert len(texts) == 1 and "BTC/USDT" in texts[0] and "50000" in texts[0]
    rows = client.get("/api/me/alerts").json()
    assert rows[0]["triggered_at"] is None and rows[1]["triggered_at"] is not None  # waiting ones first
    assert client.delete(f"/api/me/alerts/{rows[0]['id']}").status_code == 204


def test_alerts_of_others_cannot_be_removed(client, monkeypatch):
    _known(monkeypatch)
    register(client)
    a = client.post("/api/me/alerts", json={"symbol": "BTC/USDT", "direction": "above", "price": "1"}).json()
    client.post("/api/auth/logout")
    register(client, email="other@example.com")
    assert client.delete(f"/api/me/alerts/{a['id']}").status_code == 404


def test_admin_sees_the_audit_log(client):
    register(client)
    rows = client.get("/api/admin/audit").json()
    assert rows[0]["action"] == "register" and rows[0]["user"]
