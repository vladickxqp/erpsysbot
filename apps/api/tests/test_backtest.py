from dataclasses import replace
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from vektor.modules.backtest import engine
from vektor.modules.strategy.trend_momentum import Params

# Looser entry filter so synthetic data produces enough trades to test the mechanics.
LOOSE = Params(rsi_min=45, rsi_max=80, volume_min_ratio=0.8, max_cost_share=0.5)


def synthetic(days=120, drift=0.00012, vol=0.004, seed=7):
    rng = np.random.default_rng(seed)
    n = days * 96
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    rets = drift + vol * rng.standard_normal(n)
    close = 30000 * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[close[0]], close[:-1]])
    wiggle = np.abs(vol * rng.standard_normal(n)) * close
    high = np.maximum(open_, close) + wiggle
    low = np.minimum(open_, close) - wiggle
    volume = rng.gamma(2.0, 50.0, n) * (1 + (rng.random(n) < 0.1) * 2)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)


@pytest.fixture(scope="module")
def uptrend():
    return synthetic()


@pytest.fixture(scope="module")
def result(uptrend):
    return engine.run(uptrend, LOOSE)


def test_resample_keeps_only_complete_candles():
    df = synthetic(days=2)
    h4 = engine.resample(df.iloc[:-3], "4h")  # last 4h candle incomplete
    assert len(h4) == 11
    assert h4["high"].iloc[0] == df["high"].iloc[:16].max()
    assert h4["open"].iloc[0] == df["open"].iloc[0] and h4["close"].iloc[0] == df["close"].iloc[15]


def test_money_adds_up(result):
    assert result.metrics["trades"] > 0, result.refused
    assert result.final == pytest.approx(result.initial + sum(t.pnl for t in result.trades), abs=1e-6)
    for t in result.trades:
        assert t.fees > 0
        assert pd.Timestamp(t.exit_time) > pd.Timestamp(t.entry_time)
        assert t.stop < t.entry


def test_every_trade_respects_the_risk_limit(result):
    for t in result.trades:
        if t.exit_reason == "stop_loss":
            # gaps can cost a little more than planned, but never a multiple of the 0.5 % budget
            assert -t.pnl <= max(result.final, result.initial) * 0.005 * 1.5
    assert result.metrics["max_drawdown_pct"] < 10.5


def test_no_look_ahead(uptrend, result):
    """Trades finished before a cut-off are identical whether or not later data exists."""
    cut = uptrend.index[len(uptrend) * 2 // 3]
    short = engine.run(uptrend.loc[:cut], LOOSE)
    done_before = [t for t in result.trades if pd.Timestamp(t.exit_time) < cut - pd.Timedelta(hours=2)]
    assert done_before
    assert [(t.entry_time, t.exit_time, t.entry) for t in short.trades[: len(done_before)]] == [
        (t.entry_time, t.exit_time, t.entry) for t in done_before
    ]


def test_fees_and_slippage_cost_money(uptrend):
    free = engine.run(uptrend, replace(LOOSE, fee_rate=0.0, slippage_rate=0.0))
    costly = engine.run(uptrend, replace(LOOSE, fee_rate=0.002, slippage_rate=0.001))
    assert free.metrics["trades"] > 0
    assert costly.final < free.final


def test_downtrend_does_not_buy():
    down = synthetic(drift=-0.00015, seed=3)
    r = engine.run(down, LOOSE)
    assert r.metrics["trades"] <= 2
    assert r.final == pytest.approx(r.initial + sum(t.pnl for t in r.trades), abs=1e-6)


def test_broken_data_is_refused():
    df = synthetic(days=3)
    bad = df.copy()
    bad.iloc[10, bad.columns.get_loc("high")] = bad["low"].iloc[10] - 1
    with pytest.raises(ValueError, match="ohlc_inconsistent"):
        engine.run(bad, LOOSE)
    with pytest.raises(ValueError, match="duplicates"):
        engine.run(pd.concat([df, df.iloc[-5:]]).sort_index(), LOOSE)


def test_metrics_shape(result):
    m = result.metrics
    for key in (
        "net_profit",
        "gross_profit",
        "gross_loss",
        "win_rate",
        "profit_factor",
        "sharpe",
        "sortino",
        "max_drawdown_pct",
        "avg_trade",
        "exposure_pct",
    ):
        assert key in m
    assert m["gross_profit"] - m["gross_loss"] == pytest.approx(m["net_profit"], abs=1e-6)


@pytest.mark.parametrize("market", ["spot", "perp"])
def test_a_test_that_stops_early_closes_at_its_own_last_price(uptrend, market):
    # A position open at the end of a shortened test is closed there, not at the last price of all data.
    seen = 0
    for day in range(30, 115, 3):
        end = uptrend.index[0] + timedelta(days=day)
        r = engine.run(uptrend, LOOSE, end=end, market=market)
        for trade in r.trades:
            assert pd.Timestamp(trade.exit_time) <= end
            if trade.exit_reason == "end_of_test":
                seen += 1
                last = float(uptrend["close"].loc[: end - timedelta(minutes=15)].iloc[-1])
                assert trade.exit == pytest.approx(last, rel=0.002)
    assert seen, "no test ended with an open position"


def test_walk_forward_only_judges_unseen_data(uptrend):
    grid = [LOOSE, replace(LOOSE, reward_risk=3.0)]
    wf = engine.walk_forward(uptrend, grid, train=timedelta(days=20), test=timedelta(days=10), min_trades=1)
    assert wf["windows"]
    for w in wf["windows"]:
        assert pd.Timestamp(w["test_start"]) >= pd.Timestamp(w["train_start"]) + pd.Timedelta(days=20)


def test_mirror_turns_the_price_upside_down():
    df = synthetic(days=3)
    m = engine.mirror(df)
    k = engine.mirror_k(df)
    assert m["close"].iloc[0] == pytest.approx(df["close"].iloc[0])  # same scale at the start
    assert (m["high"] >= m["low"]).all() and (m["high"] == k / df["low"]).all()
    assert engine.mirror(m)["close"].iloc[-1] == pytest.approx(df["close"].iloc[-1], rel=1e-6)


def test_short_in_a_falling_market_books_every_trade_correctly():
    falling = synthetic(drift=-0.00012)
    res = engine.run(falling, LOOSE, side="short")
    assert res.trades and all(t.side == "short" for t in res.trades)
    for t in res.trades:
        assert t.stop > t.entry > t.take  # stop above, target below
        gross = t.qty * (t.entry - t.exit)
        assert t.pnl == pytest.approx(gross - t.fees - t.funding)
        if t.exit_reason == "stop_loss":
            assert t.exit >= t.stop
    assert res.final == pytest.approx(res.initial + sum(t.pnl for t in res.trades))
    assert sum(t.pnl for t in res.trades) > 0  # the mirrored strategy trades the fall


def test_short_receives_positive_funding():
    falling = synthetic(drift=-0.00012)
    idx = pd.date_range(falling.index[0].floor("D"), falling.index[-1], freq="8h")
    paid = engine.run(falling, LOOSE, side="short", funding=pd.Series(0.0001, index=idx))
    none = engine.run(falling, LOOSE, side="short")
    assert [t.entry_time for t in paid.trades] == [t.entry_time for t in none.trades]
    assert all(t.funding <= 0 for t in paid.trades) and any(t.funding < 0 for t in paid.trades)
    assert paid.final > none.final


def test_long_results_do_not_change_with_the_short_code(result):
    again = engine.run(synthetic(), LOOSE, side="long")
    assert [(t.entry_time, t.pnl) for t in again.trades] == [(t.entry_time, t.pnl) for t in result.trades]
    assert all(t.side == "long" and t.funding == 0 for t in again.trades)


def test_futures_long_uses_lower_fees_and_pays_positive_funding():
    rising = synthetic()
    spot = engine.run(rising, LOOSE)
    perp = engine.run(rising, LOOSE, market="perp")
    assert perp.trades and all(t.side == "long" for t in perp.trades)
    for t in perp.trades:
        assert t.stop < t.entry < t.take
        assert t.pnl == pytest.approx(t.qty * (t.exit - t.entry) - t.fees - t.funding)
        assert t.fees == pytest.approx(t.qty * (t.entry + t.exit) * engine.PERP_FEE)
    assert perp.final == pytest.approx(perp.initial + sum(t.pnl for t in perp.trades))
    idx = pd.date_range(rising.index[0].floor("D"), rising.index[-1], freq="8h")
    paying = engine.run(rising, LOOSE, market="perp", funding=pd.Series(0.0001, index=idx))
    assert any(t.funding > 0 for t in paying.trades) and paying.final < perp.final
    assert len(spot.trades) > 0


def test_leverage_changes_the_margin_not_the_risk():
    rising = synthetic()
    one = engine.run(rising, LOOSE, market="perp", max_leverage=1)
    ten = engine.run(rising, LOOSE, market="perp", max_leverage=10)
    assert not any(t.exit_reason == "liquidation" for t in ten.trades)  # liquidation stays beyond the stop
    # with leverage the size is no longer capped by the cash, but every loss stays near the 0.5 % risk budget
    worst = max(-t.pnl for t in ten.trades)
    assert worst <= 0.01 * max(e for _, e in ten.equity)
    assert len(one.trades) > 0 and len(ten.trades) > 0
