"""Indicators against hand-computed values and known properties."""

import numpy as np
import pandas as pd
import pytest

from vektor.modules.analysis import indicators as ind


def series(values):
    return pd.Series([float(v) for v in values])


def test_ema_seed_and_recursion():
    s = series([1, 2, 3, 4, 5, 6])
    e = ind.ema(s, 3)
    assert np.isnan(e[0]) and np.isnan(e[1])
    assert e[2] == pytest.approx(2.0)  # SMA(1,2,3)
    assert e[3] == pytest.approx(0.5 * 4 + 0.5 * 2.0)  # alpha = 2/(3+1)
    assert e[5] == pytest.approx(5.0)


def test_ema_of_constant_is_constant():
    assert np.allclose(ind.ema(series([7] * 30), 10).dropna(), 7.0)


def test_rsi_extremes_and_wilder_value():
    assert ind.rsi(series(range(1, 40)), 14).iloc[-1] == pytest.approx(100.0)
    assert ind.rsi(series(range(40, 1, -1)), 14).iloc[-1] == pytest.approx(0.0)
    assert ind.rsi(series([5] * 20), 14).iloc[-1] == pytest.approx(50.0)
    # Alternating +1 / -1: gains and losses equal -> RSI 50 after seeding
    alt = series([10, 11] * 20)
    value = ind.rsi(alt, 14).iloc[-1]
    assert 40 < value < 60


def test_rsi_classic_reference():
    # The well-known worked example (StockCharts) prints 70.53 using rounded averages (0.24 / 0.10);
    # with unrounded averages the same 14 changes give 70.464.
    closes = [
        44.34,
        44.09,
        44.15,
        43.61,
        44.33,
        44.83,
        45.10,
        45.42,
        45.84,
        46.08,
        45.89,
        46.03,
        45.61,
        46.28,
        46.28,
    ]
    assert ind.rsi(series(closes), 14).iloc[-1] == pytest.approx(70.464, abs=0.001)


def test_macd_is_zero_on_flat_series_and_positive_in_uptrend():
    flat = ind.macd(series([100] * 60))
    assert flat["macd"].dropna().abs().max() == pytest.approx(0)
    up = ind.macd(series(np.linspace(100, 200, 80)))
    assert up["macd"].iloc[-1] > 0
    assert not np.isnan(up["hist"].iloc[-1])
    assert np.isnan(up["signal"].iloc[24 + 7])  # signal needs 9 MACD values (first MACD at index 25)


def test_atr_true_range_and_seed():
    high = series([10, 11, 12, 11])
    low = series([9, 9, 10, 8])
    close = series([9.5, 10.5, 11, 9])
    tr = ind.true_range(high, low, close)
    assert list(tr) == [1.0, 2.0, 2.0, 3.0]  # gaps to previous close count
    a = ind.atr(high, low, close, 2)
    assert a[1] == pytest.approx(1.5)
    assert a[3] == pytest.approx((((1.5 * 1 + 2) / 2) * 1 + 3) / 2)


def test_volume_ratio_excludes_current_candle():
    v = series([10] * 20 + [30])
    assert ind.volume_ratio(v, 20).iloc[-1] == pytest.approx(3.0)


def test_swing_levels_ignore_unconfirmed_bars():
    high = series([1, 2, 5, 2, 1, 1, 1, 9])  # 9 is in the last `window` bars -> not confirmed
    low = series([1, 1, 0.5, 1, 1, 1, 1, 1])
    levels = ind.swing_levels(high, low, window=2)
    assert levels["resistance"] == [5.0]
    assert levels["support"] == [0.5]


def test_no_look_ahead_values_do_not_change_when_future_is_appended():
    rng = np.random.default_rng(1)
    close = pd.Series(100 + rng.standard_normal(300).cumsum())
    df = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1000.0})
    full = ind.add_all(df)
    part = ind.add_all(df.iloc[:250])
    cols = ["ema20", "ema50", "ema200", "rsi14", "macd", "macd_signal", "atr14", "vol_ratio"]
    pd.testing.assert_frame_equal(full[cols].iloc[:250], part[cols])
