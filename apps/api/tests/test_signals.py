from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.analysis.service import analyse_frame
from vektor.modules.marketdata.models import Candle
from vektor.modules.signals import service
from vektor.modules.signals.models import TradingSignal
from vektor.modules.strategy.base import Decision

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def store(db, symbol, tf, closes, end):
    minutes = {"15m": 15, "1h": 60, "4h": 240}[tf]
    n = len(closes)
    start = end - timedelta(minutes=minutes * n)
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        db.add(
            Candle(
                exchange="bybit",
                symbol=symbol,
                timeframe=tf,
                ts=start + timedelta(minutes=minutes * i),
                open=Decimal(str(o)),
                high=Decimal(str(max(o, c) * 1.002)),
                low=Decimal(str(min(o, c) * 0.998)),
                close=Decimal(str(c)),
                volume=Decimal("100"),
            )
        )


def seed(db, symbol="BTC/USDT"):
    t = np.arange(400)
    store(db, symbol, "1h", list(100 + 0.05 * t + np.sin(t / 5)), NOW)
    store(db, symbol, "4h", list(80 + 0.1 * t), NOW)
    store(db, symbol, "15m", list(119 + np.sin(t / 7)), NOW)
    db.commit()


class Always:
    """A stand-in strategy that always proposes an entry, to test the scanner's bookkeeping."""

    class SPEC:
        id, version, name = "always", "0.0.1", "Always"

    class Params:
        pass

    @staticmethod
    def evaluate(h4, h1, m15, p):
        e = float(h1["close"].iloc[-1])
        return Decision("enter_long", [], e, e * 0.98, e * 1.04, 2.0)


def test_scanner_stores_one_signal_per_candle_and_skips_stale_data(monkeypatch):
    monkeypatch.setattr(service.registry, "STRATEGIES", {"always": Always})
    with new_session() as db:
        seed(db)
        first = service.scan_symbol(db, "bybit", "BTC/USDT", now=NOW + timedelta(minutes=5))
        db.commit()
        again = service.scan_symbol(db, "bybit", "BTC/USDT", now=NOW + timedelta(minutes=10))
        db.commit()
        assert len(first) == 2 and again == []  # the long side and the short side
        sig = db.query(TradingSignal).filter_by(direction="long").one()
        assert sig.candle_time == NOW and sig.regime and 0 <= sig.regime_confidence <= 1
        short = db.query(TradingSignal).filter_by(direction="short").one()
        assert short.strategy_id == "always.short" and short.stop > short.entry > short.take
        assert service.scan_symbol(db, "bybit", "BTC/USDT", now=NOW + timedelta(hours=5)) == []


def test_signals_resolve_stop_first_then_take_then_expire():
    with new_session() as db:

        def sig(stop, take, t, sid):
            s = TradingSignal(
                exchange="bybit",
                symbol="ETH/USDT",
                strategy_id=sid,
                strategy_version="1",
                timeframe="1h",
                candle_time=t,
                entry=Decimal("100"),
                stop=Decimal(str(stop)),
                take=Decimal(str(take)),
                rr_after_costs=2,
                regime="sideways",
                regime_confidence=0.5,
                checks=[],
            )
            db.add(s)
            return s

        store(db, "ETH/USDT", "15m", [100, 101, 103, 99, 96], NOW + timedelta(minutes=75))
        a = sig(97, 102, NOW, "a")  # take touched (103) before the stop (96) -> take
        b = sig(99.5, 110, NOW, "b")  # stop first
        c = sig(50, 200, NOW - timedelta(hours=80), "c")  # nothing touched and too old -> expired
        db.commit()
        assert service.resolve_open(db, "bybit", now=NOW + timedelta(hours=2)) == 3
        assert (a.status, round(a.result_r, 2)) == ("hit_take", 0.67)
        assert (b.status, b.result_r) == ("hit_stop", -1.0)
        assert c.status == "expired"
        s = sig(104, 97, NOW, "s.short")
        s.direction = "short"
        store(db, "ETH/USDT", "15m", [100, 99, 96.5, 101, 105], NOW + timedelta(hours=3, minutes=15))
        db.commit()
        service.resolve_open(db, "bybit", now=NOW + timedelta(hours=4))
        assert (s.status, round(s.result_r, 2)) == ("hit_take", 0.75)  # target 97 below, before the stop 104


def test_analysis_frame_and_api(client, monkeypatch):
    register(client)
    with new_session() as db:
        seed(db)
    t = np.arange(300)
    idx = pd.date_range("2026-01-01", periods=300, freq="1h", tz="UTC")
    df = pd.DataFrame(
        {"open": 100 + t * 0.1, "high": 101 + t * 0.1, "low": 99 + t * 0.1, "close": 100.5 + t * 0.1, "volume": 100.0},
        index=idx,
    )
    a = analyse_frame(df)
    assert a["enough_data"] and a["regime"]["label"] and a["rsi14"] is not None
    from vektor.modules.analysis import service as analysis

    with new_session() as db:
        [row] = analysis.overview(db, ["BTC/USDT"], live=False)
    assert row["ticker"] is None and row["h1"]["enough_data"] and row["h4"]["enough_data"]
    assert row["h1"]["regime"]["label"] and row["h1"]["levels"].keys() == {"support", "resistance"}
    assert client.get("/api/signals").json() == []
    stats = client.get("/api/signals/stats").json()
    assert "trend_pullback" in stats and stats["trend_pullback"]["open"] == 0
    assert {s["id"] for s in client.get("/api/strategies").json()} >= {"trend_pullback", "breakout"}


def test_market_state_change_is_reported_once_and_small_shifts_are_not(client, monkeypatch):
    from sqlalchemy import select

    from vektor.modules.notify.models import Notification
    from vektor.modules.signals import service as signals
    from vektor.modules.signals.models import MarketState

    assert signals.worth_reporting("bearish/normal", "sideways/normal")
    assert signals.worth_reporting("bullish/normal", "bullish/high")
    assert not signals.worth_reporting("bullish/normal", "bullish/compression")
    register(client, interface_locale="ru")
    states = iter(["bearish/normal", "bearish/compression", "sideways/compression", "sideways/compression"])
    monkeypatch.setattr(signals, "market_state", lambda db, exchange, symbol: next(states))
    with new_session() as db:
        assert signals.track_states(db, "bybit", ["SOL/USDT"]) == []  # first look: nothing to compare with
        assert signals.track_states(db, "bybit", ["SOL/USDT"]) == []  # only volatility shifted
        assert signals.track_states(db, "bybit", ["SOL/USDT"]) == [
            ("SOL/USDT", "bearish/compression", "sideways/compression")
        ]
        assert signals.track_states(db, "bybit", ["SOL/USDT"]) == []
        db.commit()
        notes = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "regime"))]
        assert len(notes) == 1 and "SOL" in notes[0] and "боковик" in notes[0] and "падение" in notes[0]
        assert db.get(MarketState, ("bybit", "SOL/USDT")).state == "sideways/compression"


def test_a_spike_bar_gives_no_signal():
    idx = pd.date_range("2026-11-01", periods=40, freq="1h", tz="UTC")
    calm = pd.DataFrame({"high": 101.0, "low": 99.0, "atr14": 2.0, "close": 100.0}, index=idx)
    assert not service.spike(calm)
    spiky = calm.copy()
    spiky.iloc[-1, spiky.columns.get_loc("high")] = 115.0
    assert service.spike(spiky)
