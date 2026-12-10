"""Strategy G — Donchian Slow: the Donchian Trend rules on the scale of days.

The same 4h candles and the same rules as Donchian Trend, with the channel stretched to the classic 20/10 days:
enter when a 4h candle closes above the highest high of the previous 120 candles (20 days) above the 4h EMA 200,
leave when one closes below the lowest low of the previous 60 (10 days); the stop sits 5 x ATR(4h) away (about two
daily ATR). About one trade per coin every few months, so costs hardly matter and single coins never collect
enough trades to be judged alone: the strategy is admitted as a family, on all coins together (research.family).
Measured 2026-12-10 on 29 coins with these fixed parameters: long positive in both periods and on the 12 coins
that had not been looked at before; the short side earned in the falling market only and is forward-tested.
"""

from dataclasses import dataclass

import pandas as pd

from vektor.modules.strategy import donchian_trend
from vektor.modules.strategy.base import Decision, StrategySpec

SPEC = StrategySpec(
    id="donchian_slow",
    version="1.0.0",
    name="Donchian Slow",
    timeframes=("4h",),
    regimes=("strong_uptrend", "weak_uptrend"),
    description="4h close above the 20-day high in a 4h uptrend; exit below the 10-day low.",
)


@dataclass(frozen=True)
class Params(donchian_trend.Params):
    entry_bars: int = 120
    exit_bars: int = 60
    stop_atr: float = 5.0


def evaluate(h4: pd.DataFrame, h1: pd.DataFrame, m15: pd.DataFrame | None, p: Params = Params()) -> Decision:
    return donchian_trend.evaluate(h4, h1, m15, p)


def exit_signal(h4: pd.DataFrame, h1: pd.DataFrame, p: Params = Params()) -> str | None:
    return donchian_trend.exit_signal(h4, h1, p)
