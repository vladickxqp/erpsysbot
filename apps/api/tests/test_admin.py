from datetime import UTC, datetime, timedelta

from tests.conftest import register
from vektor.core.db import new_session
from vektor.jobs.models import Job
from vektor.modules.admin import service
from vektor.modules.admin.models import Heartbeat
from vektor.modules.marketdata.models import MarketDataMeta


def test_only_the_first_account_is_admin(client):
    me = register(client).json()
    assert me["is_admin"] is True
    assert client.get("/api/me").json()["is_admin"] is True
    assert client.get("/api/admin/system").status_code == 200
    client.post("/api/auth/logout")
    other = register(client, email="max@example.org", name="Max").json()
    assert other["is_admin"] is False
    r = client.get("/api/admin/system")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


def test_requires_login(client):
    assert client.get("/api/admin/system").status_code == 401


def test_system_reports_worker_queue_and_freshness(client):
    register(client)
    now = datetime.now(UTC)
    with new_session() as db:
        r = service.system(db, now)
        assert r["worker"] == {"last_beat": None, "alive": False, "info": {}}
        service.beat(db, "worker", {"jobs_done": 3})
        db.add(Job(kind="marketdata.sync", payload={}, status="failed", error="timeout", max_attempts=1))
        db.add(Job(kind="signals.scan", payload={}, status="queued", run_after=now - timedelta(minutes=5)))
        db.add(
            MarketDataMeta(
                exchange="bybit",
                symbol="BTC/USDT",
                timeframe="15m",
                source="test",
                last_candle_ts=now - timedelta(minutes=20),
                last_sync_at=now,
            )
        )
        db.add(
            MarketDataMeta(
                exchange="bybit",
                symbol="BTC/USDT",
                timeframe="1h",
                source="test",
                last_candle_ts=now - timedelta(hours=5),
                last_sync_at=now,
                last_error="rate limit",
            )
        )
        db.commit()
    body = client.get("/api/admin/system").json()
    assert body["worker"]["alive"] is True and body["worker"]["info"] == {"jobs_done": 3}
    assert body["queue"]["due"] == 1 and body["queue"]["last_24h"]["marketdata.sync"] == {"failed": 1}
    assert body["failures"][0]["kind"] == "marketdata.sync" and body["failures"][0]["error"] == "timeout"
    fresh = {(s["symbol"], s["timeframe"]): s for s in body["market_data"]}
    assert fresh[("BTC/USDT", "15m")]["fresh"] is True
    assert fresh[("BTC/USDT", "1h")]["fresh"] is False and fresh[("BTC/USDT", "1h")]["error"] == "rate limit"
    assert body["users"] == 1 and body["database"] == "ok"
    assert any(a["action"] == "register" for a in body["audit"])


def test_stale_heartbeat_is_not_alive(client):
    register(client)
    with new_session() as db:
        db.add(Heartbeat(name="worker", beat_at=datetime.now(UTC) - timedelta(minutes=10), info={}))
        db.commit()
        assert service.system(db)["worker"]["alive"] is False
