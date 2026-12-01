"""Strategy A — Trend Following with pullback entry (spot, long only).

Idea: in an established 4h uptrend, wait for the 1h price to pull back to dynamic support (EMA 20) without
breaking the trend (EMA 50), then enter when momentum turns up again. The stop sits below the pullback low.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Checks, Decision, StrategySpec, last, net_rr, net_target, round_trip_cost

SPEC = StrategySpec(
    id="trend_pullback",
    version="1.1.0",
    name="Trend Pullback",
    timeframes=("4h", "1h"),
    regimes=("strong_uptrend", "weak_uptrend"),
    description="4h uptrend; 1h pullback to EMA20 holding above EMA50; entry when price and RSI turn up.",
)


@dataclass(frozen=True)
class Params:
    adx_min: float = 18.0
    pullback_bars: int = 6
    support_atr: float = 0.25  # how close the pullback low must come to EMA 20, in ATR
    break_atr: float = 0.5  # how far below EMA 50 the pullback may go before the trend counts as broken
    rsi_min: float = 40.0
    rsi_max: float = 65.0
    volume_min_ratio: float = 0.9
    stop_buffer_atr: float = 0.25
    stop_min_atr: float = 1.0
    stop_max_atr: float = 3.0
    reward_risk: float = 2.0
    max_cost_share: float = 0.25
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    max_hold_hours: int = 0  # 0 = no time exit


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    t, s = last(h4), last(h1)
    c = Checks()
    if (
        t is None
        or s is None
        or len(h1) < p.pullback_bars + 2
        or pd.isna(t.get("ema200"))
        or pd.isna(t.get("adx"))
        or pd.isna(s.get("ema50"))
        or pd.isna(s.get("atr14"))
    ):
        c.add("data", False, None, "enough history for EMA 200 and ADX (4h), EMA 50 and ATR (1h)")
        return Decision("none", c.items)

    c.add("4h close > EMA200", t["close"] > t["ema200"], t["close"] - t["ema200"], "> 0")
    c.add("4h EMA50 > EMA200", t["ema50"] > t["ema200"], t["ema50"] - t["ema200"], "> 0")
    # the exit rule sells when the 4h close is below EMA 50: never enter in a state that is already an exit
    c.add("4h close > EMA50", t["close"] > t["ema50"], t["close"] - t["ema50"], "> 0")
    c.add("4h ADX", t["adx"] >= p.adx_min, t["adx"], f">= {p.adx_min:g}")

    atr = float(s["atr14"])
    window = h1.iloc[-(p.pullback_bars + 1) : -1]  # the candles before the current one
    touched = (window["low"] <= window["ema20"] + p.support_atr * atr).any()
    held = (window["low"] >= window["ema50"] - p.break_atr * atr).all()
    c.add(
        "1h pullback to EMA20",
        touched,
        float((window["low"] - window["ema20"]).min() / atr),
        f"<= {p.support_atr:g} ATR",
    )
    c.add(
        "1h trend held (EMA50)", held, float((window["low"] - window["ema50"]).min() / atr), f">= -{p.break_atr:g} ATR"
    )
    prev = h1.iloc[-2]
    c.add("1h close > previous high", s["close"] > prev["high"], s["close"] - prev["high"], "> 0")
    c.add("1h close > EMA20", s["close"] > s["ema20"], s["close"] - s["ema20"], "> 0")
    c.add(
        "1h RSI turning up",
        p.rsi_min <= s["rsi14"] <= p.rsi_max and s["rsi14"] > prev["rsi14"],
        s["rsi14"],
        f"{p.rsi_min:g}..{p.rsi_max:g} and rising",
    )
    c.add("1h volume", s["vol_ratio"] >= p.volume_min_ratio, s["vol_ratio"], f">= {p.volume_min_ratio:g}x")

    entry = float(s["close"])
    pullback_low = float(window["low"].min())
    stop = pullback_low - p.stop_buffer_atr * atr
    stop = min(stop, entry - p.stop_min_atr * atr)
    stop = max(stop, entry - p.stop_max_atr * atr)
    risk = entry - stop
    cost = round_trip_cost(entry, p.fee_rate, p.slippage_rate)
    take = net_target(entry, risk, cost, p.reward_risk)
    c.add("costs vs risk", cost / risk <= p.max_cost_share, cost / risk, f"<= {p.max_cost_share:g}")
    rr = net_rr(entry, stop, take, cost)
    return Decision("enter_long" if c.all_ok else "none", c.items, entry, stop, take, rr)


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    t = last(h4)
    if t is not None and not pd.isna(t.get("ema50")) and t["close"] < t["ema50"]:
        return "trend_weakened"
    return None
