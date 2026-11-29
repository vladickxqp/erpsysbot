"""Strategy C — Mean Reversion in sideways markets (spot, long only).

Idea: when the 4h market has no trend (low ADX), a 1h close below the lower Bollinger Band with an oversold RSI
is statistically stretched. Enter only once the next candle closes back inside the band, aim for the middle band,
and leave after a time limit. Disabled when the 4h market starts trending.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Checks, Decision, StrategySpec, last, net_rr, round_trip_cost

SPEC = StrategySpec(
    id="mean_reversion",
    version="1.0.0",
    name="Mean Reversion",
    timeframes=("4h", "1h"),
    regimes=("sideways", "low_volatility"),
    description="4h ADX low; 1h close below the lower band with RSI oversold, then back inside; target: middle band.",
)


@dataclass(frozen=True)
class Params:
    adx_max: float = 20.0
    max_distance_ema200: float = 0.08  # 4h price within 8 % of EMA 200: no runaway trend
    rsi_max: float = 30.0
    stop_atr: float = 1.0
    stop_buffer_atr: float = 0.25
    min_rr: float = 1.0
    max_cost_share: float = 0.35
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    max_hold_hours: int = 24
    exit_adx: float = 25.0


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    t, s = last(h4), last(h1)
    c = Checks()
    if (
        t is None
        or s is None
        or len(h1) < 5
        or pd.isna(t.get("adx"))
        or pd.isna(t.get("ema200"))
        or pd.isna(s.get("bb_lower"))
        or pd.isna(s.get("atr14"))
    ):
        c.add("data", False, None, "enough history for ADX and EMA 200 (4h), Bollinger and ATR (1h)")
        return Decision("none", c.items)

    c.add("4h ADX (no trend)", t["adx"] < p.adx_max, t["adx"], f"< {p.adx_max:g}")
    distance = abs(t["close"] / t["ema200"] - 1)
    c.add("4h near EMA200", distance <= p.max_distance_ema200, distance, f"<= {p.max_distance_ema200:g}")
    prev = h1.iloc[-2]
    c.add("1h previous close < lower band", prev["close"] < prev["bb_lower"], prev["close"] - prev["bb_lower"], "< 0")
    c.add("1h previous RSI oversold", prev["rsi14"] <= p.rsi_max, prev["rsi14"], f"<= {p.rsi_max:g}")
    c.add("1h close back inside band", s["close"] > s["bb_lower"], s["close"] - s["bb_lower"], "> 0")

    atr = float(s["atr14"])
    entry = float(s["close"])
    recent_low = float(h1["low"].iloc[-3:].min())
    stop = min(recent_low - p.stop_buffer_atr * atr, entry - p.stop_atr * atr)
    take = float(s["bb_mid"])
    risk = entry - stop
    cost = round_trip_cost(entry, p.fee_rate, p.slippage_rate)
    rr = net_rr(entry, stop, take, cost)
    c.add("target above entry", take > entry, take - entry, "> 0")
    c.add("R:R after costs", rr >= p.min_rr, rr, f">= {p.min_rr:g}")
    c.add("costs vs risk", cost / risk <= p.max_cost_share, cost / risk, f"<= {p.max_cost_share:g}")
    return Decision("enter_long" if c.all_ok else "none", c.items, entry, stop, take, rr)


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    t = last(h4)
    if t is not None and not pd.isna(t.get("adx")) and t["adx"] >= p.exit_adx:
        return "market_started_trending"
    return None
