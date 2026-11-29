"""Market regime from closed candles with indicators (see indicators.add_all)."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Regime:
    trend: str  # bull | bear | sideways | unknown
    volatility: str  # high | normal | low | unknown
    atr_pct: float | None
    atr_pct_rank: float | None  # where the current ATR% sits within the lookback (0..1)


def detect(df: pd.DataFrame, slope_bars: int = 10, lookback: int = 100) -> Regime:
    if len(df) < 200 or df["ema200"].isna().iloc[-1]:
        return Regime("unknown", "unknown", None, None)
    last = df.iloc[-1]
    slope = (df["ema50"].iloc[-1] - df["ema50"].iloc[-1 - slope_bars]) / df["ema50"].iloc[-1 - slope_bars]
    if last["close"] > last["ema200"] and last["ema50"] > last["ema200"] and slope > 0:
        trend = "bull"
    elif last["close"] < last["ema200"] and last["ema50"] < last["ema200"] and slope < 0:
        trend = "bear"
    else:
        trend = "sideways"
    atr_pct = (df["atr14"] / df["close"]).dropna()
    if len(atr_pct) < 20:
        return Regime(trend, "unknown", None, None)
    window = atr_pct.iloc[-lookback:]
    current = float(atr_pct.iloc[-1])
    rank = float((window < current).mean())
    vol = "high" if rank >= 0.8 else "low" if rank <= 0.2 else "normal"
    return Regime(trend, vol, current if np.isfinite(current) else None, rank)
