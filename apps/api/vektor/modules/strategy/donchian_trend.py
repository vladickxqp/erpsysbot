"""Strategy F — Donchian Trend on 4h candles (spot, long only).

Idea: classic trend following on a slower timeframe, where fees weigh less. Enter when a 4h candle closes above
the highest high of the previous `entry_bars` candles while the market is above its 4h EMA 200. Leave when a 4h
candle closes below the lowest low of the previous `exit_bars` candles. Few trades, wide stop, no fixed target:
the channel exit lets winners run.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy.base import Checks, Decision, StrategySpec, last, net_rr, net_target, round_trip_cost

SPEC = StrategySpec(
    id="donchian_trend",
    version="1.0.0",
    name="Donchian Trend",
    timeframes=("4h",),
    regimes=("strong_uptrend", "weak_uptrend"),
    description="4h close above the 20-candle high in a 4h uptrend; exit below the 10-candle low.",
)
H1, H4 = pd.Timedelta(hours=1), pd.Timedelta(hours=4)


@dataclass(frozen=True)
class Params:
    entry_bars: int = 20
    exit_bars: int = 10
    stop_atr: float = 2.0
    reward_risk: float = 4.0  # far target; the channel exit usually comes first
    max_cost_share: float = 0.25
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    max_hold_hours: int = 0


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    t, s = last(h4), last(h1)
    c = Checks()
    if t is None or s is None or len(h4) < p.entry_bars + 2 or pd.isna(t.get("ema200")) or pd.isna(t.get("atr14")):
        c.add("data", False, None, "4h EMA 200, ATR and the entry channel")
        return Decision("none", c.items)
    # decide once per 4h candle: at the hour in which it closed
    fresh = h4.index[-1] + H4 == h1.index[-1] + H1
    c.add("4h candle just closed", fresh, None, "decision once per 4h candle")
    channel_high = float(h4["high"].iloc[-(p.entry_bars + 1) : -1].max())
    c.add("4h close above channel high", t["close"] > channel_high, t["close"] - channel_high, "> 0")
    c.add(
        "4h previous close inside channel",
        h4["close"].iloc[-2] <= channel_high,
        h4["close"].iloc[-2] - channel_high,
        "<= 0",
    )
    c.add("4h close > EMA200", t["close"] > t["ema200"], t["close"] - t["ema200"], "> 0")
    atr = float(t["atr14"])
    entry = float(t["close"])
    stop = entry - p.stop_atr * atr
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
    t = last(h4)
    if t is None or len(h4) < p.exit_bars + 2:
        return None
    channel_low = float(h4["low"].iloc[-(p.exit_bars + 1) : -1].min())
    return "channel_exit" if t["close"] < channel_low else None
