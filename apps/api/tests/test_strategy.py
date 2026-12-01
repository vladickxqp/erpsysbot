import numpy as np
import pandas as pd
import pytest

from vektor.modules.analysis.indicators import add_all
from vektor.modules.strategy.trend_momentum import Params, evaluate


def frame(closes, volume=None, width=0.01):
    closes = np.asarray(closes, dtype=float)
    vol = np.full(len(closes), 100.0) if volume is None else np.asarray(volume, dtype=float)
    return add_all(
        pd.DataFrame(
            {
                "open": closes,
                "high": closes * (1 + width),
                "low": closes * (1 - width),
                "close": closes,
                "volume": vol,
            }
        )
    )


def test_needs_history():
    d = evaluate(frame([100] * 50), frame([100] * 50), frame([100] * 50))
    assert d.action == "none" and d.checks[0].name == "data"


def test_target_gives_net_reward_risk_after_costs():
    p = Params()
    up = frame(np.linspace(100, 160, 260))
    d = evaluate(up, up, up, p)
    assert d.rr_after_costs == pytest.approx(p.reward_risk)
    cost = d.entry * 2 * (p.fee_rate + p.slippage_rate)
    net_win = d.take - d.entry - cost
    net_loss = d.entry - d.stop + cost
    assert net_win / net_loss == pytest.approx(p.reward_risk)


def test_tight_stop_is_rejected_because_costs_dominate():
    flat = frame(np.linspace(100, 100.5, 260), width=0.0002)  # tiny ATR -> stop very close
    d = evaluate(flat, flat, flat, Params(atr_pct_min=0))
    check = next(c for c in d.checks if c.name == "costs vs risk")
    assert not check.ok and d.action == "none"


def test_every_condition_is_explained():
    up = frame(np.linspace(100, 160, 260))
    d = evaluate(up, up, up)
    names = [c.name for c in d.checks]
    assert "4h close > EMA200" in names and "1h volume" in names and "costs vs risk" in names
    assert all(c.need for c in d.checks)


def test_donchian_trend_enters_on_a_fresh_channel_break_and_exits_below_the_channel():
    import pandas as pd

    from vektor.modules.strategy import donchian_trend as dt

    def frames(closes_4h):
        idx4 = pd.date_range("2026-01-01", periods=len(closes_4h), freq="4h", tz="UTC")
        c = pd.Series(closes_4h, index=idx4, dtype=float)
        h4 = pd.DataFrame(
            {
                "open": c.shift(1).fillna(c.iloc[0]),
                "high": c + 0.5,
                "low": c - 0.5,
                "close": c,
                "ema200": 90.0,
                "atr14": 2.0,
            }
        )
        idx1 = pd.date_range(idx4[-1], periods=4, freq="1h", tz="UTC")  # the hours of the last 4h candle
        h1 = pd.DataFrame({"close": float(c.iloc[-1])}, index=idx1)
        return h4, h1

    h4, h1 = frames([100.0] * 25 + [103.0])  # closes above the 20-candle high of 100.5
    d = dt.evaluate(h4, h1, None)
    assert d.action == "enter_long" and d.stop == 103.0 - 2 * 2.0 and d.take > d.entry
    assert dt.evaluate(h4, h1.iloc[:-1], None).action == "none"  # the 4h candle has not closed yet
    again, h1b = frames([100.0] * 24 + [103.0, 103.2])  # no new high above the last candle: no second entry
    assert dt.evaluate(again, h1b, None).action == "none"
    below = h4.copy()
    below.loc[below.index[-1], "ema200"] = 110.0
    assert dt.evaluate(below, h1, None).action == "none"  # not in a 4h uptrend
    falling, _ = frames([100.0] * 25 + [98.0])
    assert dt.exit_signal(falling, h1) == "channel_exit" and dt.exit_signal(h4, h1) is None
