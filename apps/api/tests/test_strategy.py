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
