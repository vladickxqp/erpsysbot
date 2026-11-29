from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from vektor.core.db import new_session
from vektor.modules.marketdata import service
from vektor.modules.marketdata.models import Instrument, MarketDataMeta

T0 = datetime(2026, 11, 1, tzinfo=UTC)
MS = 60_000


class FakeExchange:
    """Behaves like ccxt: pages of 1000, returns the running candle last, sometimes junk rows."""

    id = "bybit"

    def __init__(self, minutes=15, count=2500, fail_after=None):
        self.minutes = minutes
        start = int(T0.timestamp() * 1000)
        self.rows = []
        price = 100.0
        for i in range(count):
            o = price
            c = price * (1.001 if i % 3 else 0.999)
            self.rows.append([start + i * minutes * MS, o, max(o, c) + 0.5, min(o, c) - 0.5, c, 10.0 + i % 7])
            price = c
        self.calls = 0
        self.fail_after = fail_after

    def load_markets(self):
        return {
            "BTC/USDT": {
                "spot": True,
                "active": True,
                "base": "BTC",
                "quote": "USDT",
                "precision": {"amount": 0.000001, "price": 0.01},
                "limits": {"amount": {"min": 0.000048}, "cost": {"min": 1}},
            },
            "OLD/USDT": {
                "spot": True,
                "active": False,
                "base": "OLD",
                "quote": "USDT",
                "precision": {},
                "limits": {},
            },
        }

    def fetch_ohlcv(self, symbol, timeframe, since=None, limit=None):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise ConnectionError("exchange unreachable")
        out = [list(r) for r in self.rows if r[0] >= since][:limit]
        if out and self.calls == 1:
            out.insert(3, [out[3][0], -1, 1, 1, 1, 1])  # junk: negative price, duplicate time
        return out

    def fetch_ticker(self, symbol):
        return {
            "last": 101.5,
            "bid": 101.4,
            "ask": 101.6,
            "percentage": 1.2,
            "quoteVolume": 5e8,
            "high": 103,
            "low": 99,
            "timestamp": int(T0.timestamp() * 1000),
        }


def test_instruments_are_stored_and_inactive_pairs_refused():
    ex = FakeExchange()
    with new_session() as db:
        [inst] = service.sync_instruments(db, ex, ["BTC/USDT"])
        db.commit()
        assert (inst.qty_step, inst.min_notional, inst.price_tick) == (D("0.000001"), D("1"), D("0.01"))
        with pytest.raises(ValueError, match="not an active spot market"):
            service.sync_instruments(db, ex, ["OLD/USDT"])
        assert db.get(Instrument, ("bybit", "BTC/USDT")) is not None


def test_closed_only_drops_the_running_candle():
    rows = [[0, 1, 1, 1, 1, 1], [15 * MS, 1, 1, 1, 1, 1]]
    assert service.closed_only(rows, "15m", datetime.fromtimestamp(29 * 60, UTC)) == rows[:1]


def test_check_rows_removes_bad_and_out_of_order():
    rows = [
        [1, 1, 2, 0.5, 1.5, 1],
        [1, 1, 2, 0.5, 1.5, 1],
        [2, 1, 0.9, 0.5, 1, 1],
        [3, 1, 2, 0.5, 1, None],
        [4, 1, 2, 1, 1.5, 3],
    ]
    assert [r[0] for r in service.check_rows(rows)] == [1, 4]


def test_sync_pages_skips_junk_and_resumes_without_duplicates():
    ex = FakeExchange(count=2500)
    now = T0 + timedelta(minutes=15 * 2400)  # candles beyond `now` are not closed yet
    with new_session() as db:
        added = service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=now)
        db.commit()
        assert added == 2400  # all closed candles; the junk row is dropped, the running candles are not stored
    with new_session() as db:
        df = service.candles_frame(db, "bybit", "BTC/USDT", "15m")
        assert len(df) == added
        assert df.index.is_monotonic_increasing and not df.index.has_duplicates
        assert (df["low"] > 0).all()
        # second run fetches only what is new
        later = now + timedelta(minutes=15 * 50)
        more = service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=later)
        db.commit()
        assert more == 50
        meta = db.get(MarketDataMeta, ("bybit", "BTC/USDT", "15m"))
        assert meta.last_error is None and meta.source == "bybit REST (public)"


def test_exchange_failure_is_recorded_not_raised(monkeypatch):
    monkeypatch.setattr(service.time, "sleep", lambda s: None)
    ex = FakeExchange(fail_after=1)
    with new_session() as db:
        service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=T0 + timedelta(days=30))
        db.commit()
        meta = db.get(MarketDataMeta, ("bybit", "BTC/USDT", "15m"))
        assert "ConnectionError" in meta.last_error
        assert meta.last_candle_ts is not None  # the first page was kept


def test_ticker_is_cached():
    ex = FakeExchange()
    service._ticker_cache.clear()
    a = service.ticker(ex, "BTC/USDT")
    service.ticker(ex, "BTC/USDT")
    assert a["last"] == 101.5 and a["change_pct"] == 1.2
    ex.fetch_ticker = lambda s: (_ for _ in ()).throw(AssertionError("should be cached"))
    service.ticker(ex, "BTC/USDT")


def test_backfill_fetches_missing_past_without_duplicates():
    ex = FakeExchange(count=3000)
    now = T0 + timedelta(minutes=15 * 3000)
    with new_session() as db:
        # first sync only covers the recent part
        recent = service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0 + timedelta(minutes=15 * 2000), now=now)
        db.commit()
        assert recent == 1000
        older = service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=now)
        db.commit()
        assert older == 2000
        df = service.candles_frame(db, "bybit", "BTC/USDT", "15m")
        assert len(df) == 3000 and not df.index.has_duplicates
        assert df.index[0] == T0
        assert service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=now) == 0


def test_transient_errors_are_retried(monkeypatch):
    monkeypatch.setattr(service.time, "sleep", lambda s: None)
    ex = FakeExchange(count=200)
    real = ex.fetch_ohlcv
    calls = {"n": 0}

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("internal error")
        return real(*a, **kw)

    ex.fetch_ohlcv = flaky
    with new_session() as db:
        added = service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=T0 + timedelta(days=3))
        db.commit()
        assert added == 200
        assert db.get(MarketDataMeta, ("bybit", "BTC/USDT", "15m")).last_error is None


def test_holes_inside_a_series_are_found_and_filled():
    ex = FakeExchange(count=600)
    now = T0 + timedelta(minutes=15 * 600)
    with new_session() as db:
        service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=now)
        db.commit()
        db.execute(
            text("DELETE FROM candles WHERE ts >= :a AND ts < :b"),
            {"a": T0 + timedelta(minutes=15 * 100), "b": T0 + timedelta(minutes=15 * 160)},
        )
        db.commit()
        assert service.find_gaps(db, "bybit", "BTC/USDT", "15m") == [
            (T0 + timedelta(minutes=15 * 100), T0 + timedelta(minutes=15 * 160))
        ]
        assert service.sync_candles(db, ex, "BTC/USDT", "15m", since=T0, now=now) == 60
        db.commit()
        assert service.find_gaps(db, "bybit", "BTC/USDT", "15m") == []
