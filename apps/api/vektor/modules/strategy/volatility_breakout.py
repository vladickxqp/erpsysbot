"""Strategy E — Volatility Breakout (spot, long only).

Idea: after a period of unusually narrow Bollinger Bands (volatility compression), a 1h close above the upper band
with rising volume marks the start of a volatility expansion. Only upward breaks are traded (spot, long only).
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Checks, Decision, StrategySpec, last, net_rr, net_target, round_trip_cost

SPEC = StrategySpec(
    id="volatility_breakout",
    version="1.0.0",
    name="Volatility Breakout",
    timeframes=("4h", "1h"),
    regimes=("low_volatility", "sideways", "weak_uptrend"),
    description="1h band width among its narrowest over 250 candles, then a close above the upper band with volume.",
)


@dataclass(frozen=True)
class Params:
    squeeze_lookback: int = 250
    range_bars: int = 20  # the squeeze range whose low carries the stop
    squeeze_rank_max: float = 0.2  # band width of the previous candle among the narrowest 20 % of the lookback
    volume_min_ratio: float = 1.3
    stop_buffer_atr: float = 0.25
    stop_min_atr: float = 1.0
    reward_risk: float = 2.0
    max_cost_share: float = 0.25
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    max_hold_hours: int = 48


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    t, s = last(h4), last(h1)
    c = Checks()
    if (
        t is None
        or s is None
        or len(h1) < p.squeeze_lookback + 2
        or pd.isna(t.get("ema200"))
        or pd.isna(s.get("bb_upper"))
        or pd.isna(s.get("atr14"))
    ):
        c.add("data", False, None, f"{p.squeeze_lookback} candles of Bollinger width (1h) and EMA 200 (4h)")
        return Decision("none", c.items)

    widths = h1["bb_width"].iloc[-(p.squeeze_lookback + 1) : -1].dropna()
    prev_width = h1["bb_width"].iloc[-2]
    rank = float((widths < prev_width).mean()) if len(widths) else 1.0
    c.add("1h squeeze before", rank <= p.squeeze_rank_max, rank, f"<= {p.squeeze_rank_max:g}")
    c.add("1h close above upper band", s["close"] > s["bb_upper"], s["close"] - s["bb_upper"], "> 0")
    c.add("1h volume", s["vol_ratio"] >= p.volume_min_ratio, s["vol_ratio"], f">= {p.volume_min_ratio:g}x")
    c.add("4h close > EMA200", t["close"] > t["ema200"], t["close"] - t["ema200"], "> 0")

    atr = float(s["atr14"])
    entry = float(s["close"])
    range_low = float(h1["low"].iloc[-(p.range_bars + 1) : -1].min())
    stop = min(range_low - p.stop_buffer_atr * atr, entry - p.stop_min_atr * atr)
    risk = entry - stop
    cost = round_trip_cost(entry, p.fee_rate, p.slippage_rate)
    take = net_target(entry, risk, cost, p.reward_risk)
    c.add("costs vs risk", cost / risk <= p.max_cost_share, cost / risk, f"<= {p.max_cost_share:g}")
    return Decision("enter_long" if c.all_ok else "none", c.items, entry, stop, take, net_rr(entry, stop, take, cost))


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    """The expansion failed if price falls back below the middle band."""
    s = last(h1)
    if s is not None and not pd.isna(s.get("bb_mid")) and s["close"] < s["bb_mid"]:
        return "expansion_failed"
    return None
