"""Strategy B — Breakout above a confirmed resistance (spot, long only).

Idea: a 1h close above the last CONFIRMED swing high, with strong relative volume and a close near the candle's
high, in a market that is not falling on 4h. Weak breakouts (close in the lower part of the candle, low volume,
already far above the level) are skipped because they often fail. The stop goes back below the broken level.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Checks, Decision, StrategySpec, last, net_rr, net_target, round_trip_cost

SPEC = StrategySpec(
    id="breakout",
    version="1.0.0",
    name="Breakout",
    timeframes=("4h", "1h"),
    regimes=("strong_uptrend", "weak_uptrend", "sideways"),
    description="1h close above the last confirmed swing high with high volume and a strong close; 4h not falling.",
)


@dataclass(frozen=True)
class Params:
    volume_min_ratio: float = 1.5
    close_position_min: float = 0.6  # close in the upper 40 % of the candle's range
    max_extension_atr: float = 1.0  # skip if the close is already more than 1 ATR above the level
    stop_below_level_atr: float = 0.5
    reward_risk: float = 2.0
    max_cost_share: float = 0.25
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    max_hold_hours: int = 72


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    t, s = last(h4), last(h1)
    c = Checks()
    if (
        t is None
        or s is None
        or len(h1) < 3
        or pd.isna(t.get("ema50"))
        or pd.isna(t.get("ema200"))
        or pd.isna(s.get("atr14"))
        or pd.isna(h1["last_swing_high"].iloc[-2])
    ):
        c.add("data", False, None, "4h EMA 50/200, 1h ATR and a confirmed swing high")
        return Decision("none", c.items)

    c.add("4h not falling (EMA50 >= EMA200)", t["ema50"] >= t["ema200"], t["ema50"] - t["ema200"], ">= 0")
    level = float(h1["last_swing_high"].iloc[-2])  # level known BEFORE the current candle
    prev = h1.iloc[-2]
    atr = float(s["atr14"])
    c.add("1h close above level", s["close"] > level, s["close"] - level, "> 0")
    c.add("1h previous close at or below level", prev["close"] <= level, prev["close"] - level, "<= 0")
    rng = float(s["high"] - s["low"])
    position = (s["close"] - s["low"]) / rng if rng > 0 else 0.0
    c.add("1h strong close", position >= p.close_position_min, position, f">= {p.close_position_min:g}")
    c.add("1h volume", s["vol_ratio"] >= p.volume_min_ratio, s["vol_ratio"], f">= {p.volume_min_ratio:g}x")
    extension = (s["close"] - level) / atr
    c.add("not overextended", extension <= p.max_extension_atr, extension, f"<= {p.max_extension_atr:g} ATR")

    entry = float(s["close"])
    stop = level - p.stop_below_level_atr * atr
    risk = entry - stop
    cost = round_trip_cost(entry, p.fee_rate, p.slippage_rate)
    take = net_target(entry, risk, cost, p.reward_risk)
    c.add(
        "costs vs risk",
        risk > 0 and cost / risk <= p.max_cost_share,
        cost / risk if risk > 0 else None,
        f"<= {p.max_cost_share:g}",
    )
    return Decision("enter_long" if c.all_ok else "none", c.items, entry, stop, take, net_rr(entry, stop, take, cost))


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    """No separate invalidation: a failed breakout falls back through the level and hits the stop placed just
    below it; the time limit (max_hold_hours) ends breakouts that go nowhere."""
    return None
