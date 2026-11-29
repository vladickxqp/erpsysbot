"""Trend Following + Momentum, spot long only.

The strategy is a pure function of closed candles. It never sizes positions and never talks to an exchange:
it proposes an entry with a stop and a target and explains every condition. The Risk Manager decides.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Check, Decision, StrategySpec

SPEC = StrategySpec(
    id="trend_momentum",
    version="1.1.0",
    name="Momentum (trend)",
    timeframes=("4h", "1h", "15m"),
    regimes=("strong_uptrend", "weak_uptrend"),
    description="4h uptrend; 1h EMA20>EMA50, MACD histogram positive and rising, RSI 50-70, volume; 15m confirmation.",
)


@dataclass(frozen=True)
class Params:
    rsi_min: float = 50.0
    rsi_max: float = 70.0
    volume_min_ratio: float = 1.2
    atr_stop_mult: float = 2.0
    reward_risk: float = 2.0
    atr_pct_min: float = 0.002  # below: market too quiet to pay fees
    atr_pct_max: float = 0.06  # above: abnormal volatility
    max_cost_share: float = 0.25  # round-trip costs may be at most this share of the planned risk
    fee_rate: float = 0.001  # per side, taker
    slippage_rate: float = 0.0005  # per side
    max_hold_hours: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> "Params":
        known = {k: float(v) for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


def _last(df: pd.DataFrame | None):
    return None if df is None or df.empty else df.iloc[-1]


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    """All frames must contain only closed candles with indicator columns (indicators.add_all)."""
    t, s, c = _last(h4), _last(h1), _last(m15)
    checks: list[Check] = []

    def add(name, ok, value, need):
        checks.append(Check(name, bool(ok), None if value is None or pd.isna(value) else float(value), need))

    if t is None or s is None or pd.isna(t.get("ema200")) or pd.isna(s.get("ema50")) or pd.isna(s.get("atr14")):
        add("data", False, None, "enough history for EMA 200 (4h) and EMA 50 (1h)")
        return Decision("none", checks)

    add("4h close > EMA200", t["close"] > t["ema200"], t["close"] - t["ema200"], "> 0")
    add("4h EMA50 > EMA200", t["ema50"] > t["ema200"], t["ema50"] - t["ema200"], "> 0")
    add("1h EMA20 > EMA50", s["ema20"] > s["ema50"], s["ema20"] - s["ema50"], "> 0")
    prev_hist = h1["macd_hist"].iloc[-2] if len(h1) > 1 else float("nan")
    add("1h MACD hist > 0", s["macd_hist"] > 0, s["macd_hist"], "> 0")
    add("1h MACD hist rising", s["macd_hist"] > prev_hist, s["macd_hist"] - prev_hist, "> 0")
    add("1h RSI in range", p.rsi_min <= s["rsi14"] <= p.rsi_max, s["rsi14"], f"{p.rsi_min:g}..{p.rsi_max:g}")
    add("1h volume", s["vol_ratio"] >= p.volume_min_ratio, s["vol_ratio"], f">= {p.volume_min_ratio:g}x")
    atr_pct = s["atr14"] / s["close"]
    add("1h ATR%", p.atr_pct_min <= atr_pct <= p.atr_pct_max, atr_pct, f"{p.atr_pct_min:g}..{p.atr_pct_max:g}")
    if c is not None and not pd.isna(c.get("ema20")):
        add("15m close > EMA20", c["close"] > c["ema20"], c["close"] - c["ema20"], "> 0")
    else:
        add("15m close > EMA20", False, None, "15m data")

    entry = float(s["close"])
    risk = p.atr_stop_mult * float(s["atr14"])
    stop = entry - risk
    # Round-trip costs (fees and slippage on entry and exit) per unit.
    cost = entry * 2 * (p.fee_rate + p.slippage_rate)
    # The target is set so that the NET reward after costs is reward_risk times the NET loss at the stop.
    take = entry + p.reward_risk * (risk + cost) + cost
    rr = (take - entry - cost) / (risk + cost) if risk > 0 else 0.0
    share = cost / risk if risk > 0 else float("inf")
    add("costs vs risk", share <= p.max_cost_share, share, f"<= {p.max_cost_share:g}")

    if all(ch.ok for ch in checks):
        return Decision("enter_long", checks, entry, stop, take, rr)
    return Decision("none", checks, entry, stop, take, rr)


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    t = _last(h4)
    if t is not None and not pd.isna(t.get("ema200")) and t["close"] < t["ema200"]:
        return "trend_broken"
    return None
