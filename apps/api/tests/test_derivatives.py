from datetime import UTC, datetime, timedelta

from vektor.core.db import new_session
from vektor.modules.marketdata import derivatives

H8, H4 = 8 * 3600_000, 4 * 3600_000
T0 = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)


class FakeDerivatives:
    id = "bybit"

    def __init__(self, n_funding=450, n_oi=900):
        self.funding = [{"timestamp": T0 + i * H8, "fundingRate": 0.0001 * (1 + i % 3)} for i in range(n_funding)]
        self.oi = [{"timestamp": T0 + i * H4, "openInterestAmount": 1000.0 + i} for i in range(n_oi)]
        self.calls = []

    def fetch_funding_rate_history(self, symbol, since=None, limit=None):
        self.calls.append(("funding", symbol))
        return [r for r in self.funding if r["timestamp"] >= since][:limit]

    def fetch_open_interest_history(self, symbol, timeframe, since=None, limit=None):
        self.calls.append(("oi", symbol, timeframe))
        return [r for r in self.oi if r["timestamp"] >= since][:limit]


def test_perpetual_symbol():
    assert derivatives.perp("SOL/USDT") == "SOL/USDT:USDT"


def test_history_is_paged_stored_once_and_continued(monkeypatch):
    monkeypatch.setattr(derivatives, "START", datetime(2026, 1, 1, tzinfo=UTC))
    ex = FakeDerivatives()
    now = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=200)
    with new_session() as db:
        assert derivatives.sync_metric(db, ex, "SOL/USDT", "funding", now) == 450
        assert derivatives.sync_metric(db, ex, "SOL/USDT", "oi", now) == 900
        assert derivatives.sync_metric(db, ex, "SOL/USDT", "funding", now) == 0  # nothing new
        ex.funding.append({"timestamp": T0 + 450 * H8, "fundingRate": 0.0005})
        assert derivatives.sync_metric(db, ex, "SOL/USDT", "funding", now) == 1
        db.commit()
        f = derivatives.frame(db, "bybit", "SOL/USDT", "funding")
        assert len(f) == 451 and f.index.is_monotonic_increasing and f.iloc[-1] == 0.0005
        assert len(derivatives.frame(db, "bybit", "SOL/USDT", "oi")) == 900
    assert ("oi", "SOL/USDT:USDT", "4h") in ex.calls


def test_values_from_the_future_are_ignored(monkeypatch):
    monkeypatch.setattr(derivatives, "START", datetime(2026, 1, 1, tzinfo=UTC))
    now = datetime(2026, 1, 2, tzinfo=UTC)  # one day: four funding times (both ends included), not 450
    with new_session() as db:
        assert derivatives.sync_metric(db, FakeDerivatives(), "BTC/USDT", "funding", now) == 4
