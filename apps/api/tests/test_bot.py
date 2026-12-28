from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from tests.conftest import ORIGIN, register
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import Bot, BotEvent, PaperAccount, Position
from vektor.modules.identity.models import User
from vektor.modules.marketdata.models import Candle, Instrument
from vektor.modules.signals.models import TradingSignal

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def quote(bid="60000", ask="60010", last="60005", volume="50000000"):
    return lambda symbol: {"bid": bid, "ask": ask, "last": last, "quote_volume": volume}


def setup_market(db):
    db.add(
        Instrument(
            exchange="bybit",
            symbol="BTC/USDT",
            base="BTC",
            quote="USDT",
            qty_step=D("0.000001"),
            min_qty=D("0.000001"),
            min_notional=D("1"),
            price_tick=D("0.1"),
            updated_at=NOW,
        )
    )


def add_signal(db, created=NOW, entry="60000", stop="58800", take="62500", strategy="trend_pullback"):
    s = TradingSignal(
        exchange="bybit",
        symbol="BTC/USDT",
        strategy_id=strategy,
        strategy_version="1.0.0",
        timeframe="1h",
        candle_time=created,
        entry=D(entry),
        stop=D(stop),
        take=D(take),
        rr_after_costs=2.0,
        regime="weak_uptrend",
        regime_confidence=0.6,
        checks=[],
    )
    s.created_at = created
    db.add(s)
    return s


def candle(db, ts, low, high, close=None, open_=None):
    close = close or (low + high) / 2
    db.add(
        Candle(
            exchange="bybit",
            symbol="BTC/USDT",
            timeframe="15m",
            ts=ts,
            open=D(str(open_ or close)),
            high=D(str(high)),
            low=D(str(low)),
            close=D(str(close)),
            volume=D("10"),
        )
    )


@pytest.fixture
def user(client):
    uid = register(client).json()["id"]
    with new_session() as db:
        return db.get(User, uid).id


def running_bot(db, owner):
    bot, account = service.get_or_create(db, owner)
    bot.status = "RUNNING"
    bot.last_tick_at = NOW - timedelta(minutes=30)
    return bot, account


def test_signal_becomes_paper_position_once_with_risk_respected(user):
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        sig = add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        [pos] = db.scalars(select(Position)).all()
        assert pos.mode == "paper" and pos.signal_id == sig.id
        assert pos.entry_price > D("60010")  # ask plus slippage, never the last price
        assert pos.initial_risk <= D("0.50")  # 0.5 % of 100
        assert account.cash < D("100")
        # a second tick with the same signal does not buy again
        bot.last_tick_at = NOW - timedelta(minutes=30)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=1))
        db.commit()
        assert len(db.scalars(select(Position)).all()) == 1
        assert db.scalars(select(BotEvent).where(BotEvent.kind == "entry")).first() is not None


def test_stop_checked_before_target_and_money_adds_up(user):
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        pos = db.scalars(select(Position)).one()
        candle(db, NOW, 59500, 60500)
        candle(db, NOW + timedelta(minutes=15), 58000, 63000)  # both touched: stop wins
        db.commit()
        service.tick(db, bot, quote(), now=NOW + timedelta(hours=1))
        db.commit()
        db.refresh(pos)
        assert pos.status == "closed" and pos.exit_reason == "stop_loss" and pos.pnl < 0
        assert account.cash == pytest.approx(D("100") + pos.pnl)
        assert account.consecutive_losses == 1


def test_daily_loss_locks_the_bot_and_refuses_signals(user):
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        account.day = NOW.date().isoformat()
        account.day_start_equity = D("100")
        account.cash = D("98")  # already 2 % down today
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        assert bot.status == "RISK_LOCKED" and bot.status_reason == "daily_loss"
        assert db.scalars(select(Position)).all() == []


def test_spread_rejection_is_logged_with_reason(user):
    with new_session() as db:
        setup_market(db)
        bot, _ = running_bot(db, user)
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(bid="59000", ask="60010"), now=NOW)
        db.commit()
        ev = db.scalars(select(BotEvent).where(BotEvent.kind == "rejected")).one()
        assert "spread_too_wide" in ev.data["reasons"]


def test_paused_bot_does_nothing(user, monkeypatch):
    with new_session() as db:
        setup_market(db)
        bot, _ = service.get_or_create(db, user)
        bot.status = "PAUSED"
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
    monkeypatch.setattr(service, "live_quote", quote())
    from vektor.jobs.models import Job

    with new_session() as db:
        service.tick_job(db, Job(kind="bot.tick", payload={}))
        db.commit()
        assert db.scalars(select(Position)).all() == []


def test_api_controls_settings_and_isolation(client, monkeypatch):
    monkeypatch.setattr(service, "live_quote", quote())
    register(client)
    bot = client.get("/api/bot").json()
    assert bot["status"] == "STOPPED" and bot["mode"] == "paper" and bot["live_available"] is False
    assert client.post("/api/bot/start").json()["status"] == "RUNNING"
    assert client.post("/api/bot/pause").json()["status"] == "PAUSED"
    r = client.post("/api/bot/go_live")
    assert r.status_code == 403 and r.json()["error"]["code"] == "live_not_available"
    r = client.put("/api/bot", json={"risk": {"risk_per_trade": "0.05"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "risk_out_of_range"
    r = client.put("/api/bot", json={"risk": {"risk_per_trade": "0.01"}, "strategies": ["breakout"]})
    assert r.json()["risk"]["risk_per_trade"] == "0.01" and r.json()["strategies"] == ["breakout"]
    assert client.put("/api/bot", json={"strategies": ["magic"]}).status_code == 422
    dash = client.get("/api/dashboard").json()
    assert D(dash["equity"]) == 100 and dash["trades"] == 0 and dash["win_rate"] is None
    assert any(e["kind"] == "status" for e in dash["events"])
    assert client.get("/api/trades").json() == []
    assert client.get("/api/trades.csv").text.startswith("closed_at,")

    other = TestClient(client.app, base_url="http://vektor.test")
    other.headers.update(ORIGIN)
    register(other, email="mallory@example.org")
    assert other.get("/api/bot").json()["strategies"] != ["breakout"]  # separate bot
    events = other.get("/api/bot/events").json()  # only the start of their own bot
    assert [e["message"] for e in events] == ["new account -> RUNNING"]
    with new_session() as db:
        assert len(db.scalars(select(Bot)).all()) == 2 and len(db.scalars(select(PaperAccount)).all()) == 2


def test_emergency_stop_closes_open_positions(user, monkeypatch):
    monkeypatch.setattr(service, "live_quote", quote(bid="61000", ask="61010", last="61005"))
    with new_session() as db:
        setup_market(db)
        bot, _ = running_bot(db, user)
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        service.set_status(db, bot, "emergency_stop")
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert bot.status == "STOPPED" and pos.status == "closed" and pos.exit_reason == "emergency_exit"


def test_weekly_loss_locks_the_bot_even_when_the_day_is_fine(user):
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        iso = NOW.isocalendar()
        account.day, account.day_start_equity = NOW.date().isoformat(), D("95.5")
        account.week, account.week_start_equity = f"{iso.year}-W{iso.week:02d}", D("100")
        account.cash = D("95.5")  # nothing lost today, 4.5 % down this week
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        assert bot.status == "RISK_LOCKED" and bot.status_reason == "weekly_loss"
        assert db.scalars(select(Position)).all() == []


def test_correlation_of_hourly_returns():
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(3)
    idx = pd.date_range("2026-11-01", periods=500, freq="1h", tz="UTC")
    base = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500))), index=idx)
    twin = base * (1 + rng.normal(0, 0.0005, 500))
    other = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500))), index=idx)
    assert service.correlation(base, twin) > 0.9
    assert abs(service.correlation(base, other)) < 0.3
    assert service.correlation(base.iloc[:50], twin.iloc[:50]) is None  # too short to judge
