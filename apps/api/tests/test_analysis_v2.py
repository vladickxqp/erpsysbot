import numpy as np
import pandas as pd
import pytest

from vektor.modules.analysis import indicators_extra as ix
from vektor.modules.analysis.indicators import add_all
from vektor.modules.analysis.regime import classify
from vektor.modules.backtest import engine
from vektor.modules.strategy import breakout, mean_reversion, registry, trend_pullback, volatility_breakout


def ohlc(closes, width=0.004, volume=100.0, start="2026-01-01"):
    c = np.asarray(closes, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    idx = pd.date_range(start, periods=len(c), freq="1h", tz="UTC")
    return pd.DataFrame(
        {
            "open": o,
            "high": np.maximum(o, c) * (1 + width),
            "low": np.minimum(o, c) * (1 - width),
            "close": c,
            "volume": np.full(len(c), volume),
        },
        index=idx,
    )


# --- indicators --------------------------------------------------------------------------------------------


def test_adx_high_in_steady_trend_and_di_direction():
    up = ohlc(np.linspace(100, 200, 120))
    d = ix.adx(up["high"], up["low"], up["close"])
    assert d["adx"].iloc[-1] > 40 and d["plus_di"].iloc[-1] > d["minus_di"].iloc[-1]
    down = ohlc(np.linspace(200, 100, 120))
    d = ix.adx(down["high"], down["low"], down["close"])
    assert d["minus_di"].iloc[-1] > d["plus_di"].iloc[-1]


def test_bollinger_formula():
    c = pd.Series([1.0, 2, 3, 4, 5] * 4)
    bb = ix.bollinger(c, n=5, k=2)
    assert bb["mid"].iloc[4] == pytest.approx(3.0)
    assert bb["upper"].iloc[4] == pytest.approx(3 + 2 * np.sqrt(2.0))
    assert bb["width"].iloc[4] == pytest.approx(4 * np.sqrt(2.0) / 3)


def test_stoch_rsi_range_and_roc():
    rng = np.random.default_rng(2)
    c = pd.Series(100 + rng.standard_normal(200).cumsum())
    st = ix.stoch_rsi(c).dropna()
    assert st["k"].between(0, 100).all()
    assert ix.roc(pd.Series([100.0, 110, 121]), 1).iloc[-1] == pytest.approx(10.0)


def test_obv_and_daily_vwap_reset():
    df = ohlc([10, 11, 10, 12] * 12)
    o = ix.obv(df["close"], df["volume"])
    assert o.iloc[1] == 100 and o.iloc[2] == 0
    v = ix.vwap_daily(df)
    first_of_day2 = df.index.get_loc(pd.Timestamp("2026-01-02", tz="UTC"))
    typical = (df["high"] + df["low"] + df["close"]) / 3
    assert v.iloc[first_of_day2] == pytest.approx(typical.iloc[first_of_day2])


def test_swings_only_known_after_confirmation():
    high = pd.Series([1, 2, 3, 9, 3, 2, 1, 1, 1, 1], dtype=float)
    low = high - 0.5
    sw = ix.confirmed_swings(high, low, window=3)
    assert np.isnan(sw["last_swing_high"].iloc[5])  # pivot at index 3 is not confirmed yet
    assert sw["last_swing_high"].iloc[6] == 9.0  # confirmed three candles later


def test_breakout_and_false_breakout():
    close = pd.Series([10, 10, 11, 10, 9, 12, 12.5, 13, 12, 9.5], dtype=float)
    level = pd.Series([np.nan, np.nan, 11, 11, 11, 11, 11, 11, 11, 11], dtype=float)
    f = ix.breakout_flags(close, level, confirm_bars=3)
    assert f["breakout"].iloc[5] and not f["false_breakout"].any()
    close2 = pd.Series([10, 10, 11, 10, 9, 12, 10.5, 11, 12, 13], dtype=float)
    f2 = ix.breakout_flags(close2, level, confirm_bars=3)
    assert f2["false_breakout"].iloc[6]


# --- regime ------------------------------------------------------------------------------------------------


def test_regime_labels():
    assert classify(add_all(ohlc(np.linspace(100, 101, 50)))).label == "uncertain"
    rng = np.random.default_rng(3)
    up = classify(add_all(ohlc(100 * np.exp(np.cumsum(0.004 + 0.006 * rng.standard_normal(400))))))
    assert up.label in ("strong_uptrend", "weak_uptrend", "high_volatility") and up.score >= 2
    assert 0 < up.confidence <= 1
    down = classify(add_all(ohlc(100 * np.exp(np.cumsum(-0.004 + 0.006 * rng.standard_normal(400))))))
    assert down.label in ("strong_downtrend", "weak_downtrend", "high_volatility") and down.score <= -2
    rng = np.random.default_rng(5)
    flat = classify(add_all(ohlc(100 + 0.3 * rng.standard_normal(400))))
    assert flat.label in ("sideways", "low_volatility", "uncertain", "high_volatility")
    assert flat.label not in ("strong_uptrend", "strong_downtrend")


def test_regime_trend_and_volatility_views():
    rng = np.random.default_rng(3)
    up = classify(add_all(ohlc(100 * np.exp(np.cumsum(0.004 + 0.006 * rng.standard_normal(400))))))
    assert up.trend == "bullish" and up.volatility in ("high", "low", "expansion", "compression", "normal")
    assert classify(add_all(ohlc(np.linspace(100, 101, 50)))).trend == "uncertain"
    # quiet market, then the candles suddenly get three times wider: volatility is high or expanding
    calm = 100 + 0.2 * rng.standard_normal(400)
    wild = calm.copy()
    wild[-12:] = 100 + 3.0 * rng.standard_normal(12)
    assert classify(add_all(ohlc(wild))).volatility in ("high", "expansion")
    # and the other way round: wide candles first, then a tight range
    tight = 100 + 3.0 * rng.standard_normal(400)
    tight[-40:] = 100 + 0.1 * rng.standard_normal(40)
    assert classify(add_all(ohlc(tight))).volatility in ("low", "compression")


def test_regime_flags_higher_timeframe_conflict():
    up = add_all(ohlc(100 * np.exp(np.linspace(0, 0.8, 400))))
    agree, against = classify(up, higher_trend="bull"), classify(up, higher_trend="bear")
    assert against.confidence == pytest.approx(agree.confidence * 0.5)
    assert "higher_timeframe_disagrees" in against.conflicts


# --- strategies --------------------------------------------------------------------------------------------


def entries(module, df, params):
    frame = add_all(df)
    hits = []
    for i in range(210, len(frame)):
        part = frame.iloc[: i + 1]
        d = module.evaluate(part, part, None, params)
        if d.action == "enter_long":
            hits.append((i, d))
    return hits


def test_trend_pullback_enters_after_a_pullback_not_at_the_top():
    t = np.arange(600)
    closes = 100 * np.exp(0.0015 * t) * (1 + 0.03 * np.sin(t / 8))
    loose = trend_pullback.Params(adx_min=10, rsi_min=20, rsi_max=80, support_atr=1.0, volume_min_ratio=0.5)
    hits = entries(trend_pullback, ohlc(closes), loose)
    assert hits
    for i, d in hits:
        assert d.stop < d.entry < d.take
        assert d.rr_after_costs == pytest.approx(2.0)
        # not bought at a local top: the last 6 candles contained a lower low than the entry
        assert closes[i - 6 : i].min() < d.entry


def test_trend_pullback_refuses_in_downtrend():
    t = np.arange(600)
    closes = 200 * np.exp(-0.0015 * t) * (1 + 0.03 * np.sin(t / 8))
    loose = trend_pullback.Params(adx_min=10, rsi_min=20, rsi_max=80, support_atr=1.0, volume_min_ratio=0.5)
    assert not entries(trend_pullback, ohlc(closes), loose)


def test_mean_reversion_buys_the_snap_back_in_a_range():
    rng = np.random.default_rng(4)
    closes = 100 + 0.4 * rng.standard_normal(600)  # noise around a level: no trend
    for d in range(300, 600, 60):
        closes[d] = 96.0  # sharp dip below the band ...
        closes[d + 1] = 98.8  # ... and a partial snap back inside it
    hits = entries(mean_reversion, ohlc(closes, width=0.002), mean_reversion.Params(rsi_max=35, min_rr=0.15))
    assert hits
    for i, d in hits:
        assert closes[i - 1] < closes[i]  # entered on the candle that came back
        assert d.take > d.entry > d.stop


def test_mean_reversion_stays_out_of_strong_trends():
    closes = 100 * np.exp(np.linspace(0, 1.2, 600))
    assert not entries(mean_reversion, ohlc(closes), mean_reversion.Params())


def test_every_strategy_runs_in_the_backtest_and_money_adds_up():
    rng = np.random.default_rng(11)
    n = 90 * 96
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    close = 30000 * np.exp(np.cumsum(0.00005 + 0.003 * rng.standard_normal(n)))
    open_ = np.concatenate([[close[0]], close[:-1]])
    m15 = pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close) * 1.001,
            "low": np.minimum(open_, close) * 0.999,
            "close": close,
            "volume": rng.gamma(2.0, 50.0, n),
        },
        index=idx,
    )
    prep = engine.prepare(m15)
    for sid, module in registry.STRATEGIES.items():
        r = engine.run(prep, module.Params(), strategy=sid)
        assert r.final == pytest.approx(r.initial + sum(t.pnl for t in r.trades), abs=1e-6), sid
        assert {t.exit_reason for t in r.trades} <= {
            "stop_loss",
            "take_profit",
            "end_of_test",
            "time_exit",
            "channel_exit",
            "trend_broken",
            "trend_weakened",
            "market_started_trending",
            "expansion_failed",
        }
        assert module.SPEC.id == sid and module.SPEC.version


def test_breakout_needs_volume_and_a_strong_close():
    t = np.arange(500)
    closes = 100 + 3 * np.sin(t / 10) + 0.004 * t  # range with slight up drift
    vol = np.full(len(t), 100.0)
    closes[400] = closes[399] + 6  # decisive break above the range
    vol[400] = 400.0
    df = ohlc(closes, width=0.001)
    df["volume"] = vol
    hits = entries(breakout, df, breakout.Params(max_extension_atr=10))
    assert any(i == 400 for i, _ in hits)
    for _, d in hits:
        assert d.stop < d.entry < d.take
    df.loc[df.index[400], "volume"] = 100.0  # same move without volume
    assert all(i != 400 for i, _ in entries(breakout, df, breakout.Params(max_extension_atr=10)))


def test_volatility_breakout_after_a_squeeze():
    t = np.arange(500)
    rng = np.random.default_rng(8)
    closes = 100 + 4 * rng.standard_normal(500).cumsum() / 10 + 0.01 * t
    closes[360:420] = closes[359] + 0.3 * np.sin(t[360:420])  # compression
    closes[420] = closes[419] + 4
    vol = np.full(len(t), 100.0)
    vol[420] = 300.0
    df = ohlc(closes, width=0.0005)
    df["volume"] = vol
    hits = entries(volatility_breakout, df, volatility_breakout.Params())
    assert any(i == 420 for i, _ in hits)
