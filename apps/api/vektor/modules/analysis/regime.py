"""Market regime from closed candles with indicators (see indicators.add_all).

classify() -> one of eight labels, a confidence in 0..1, the evidence and the conflicts.

Rules (documented so the number can be checked by hand):
1. Fewer than 200 candles or missing EMA 200 / ADX -> "uncertain" (confidence 0).
2. Volatility rank = share of the last 100 candles whose ATR% is below the current ATR%.
   rank >= 0.90 -> label "high_volatility"; rank <= 0.10 and no trend -> "low_volatility".
3. Five directional votes, each +1 (bullish) or -1 (bearish):
   close vs EMA 200, EMA 50 vs EMA 200, EMA 20 vs EMA 50, slope of EMA 50 over 10 candles,
   price structure (higher high + higher low = +1, lower high + lower low = -1, otherwise 0).
   score = sum of votes (-5..+5).
4. Trend strength from ADX: >= 25 strong, 18..25 weak, < 18 no trend.
   score >= +3 and ADX >= 25 -> strong_uptrend; score >= +2 and ADX >= 18 -> weak_uptrend;
   mirrored for downtrends; otherwise "sideways" when ADX < 18, else "uncertain" (votes and ADX disagree).
5. Two plain views next to the label, used to decide which strategies fit the market:
   trend      bullish (score >= +2 and ADX >= 18), bearish (mirrored), sideways (ADX < 18), else uncertain.
   volatility high (rank >= 0.90), low (rank <= 0.10), expansion (ATR% at least 25 % above its value
              10 candles ago), compression (at least 20 % below), else normal.
6. confidence = |score| / 5 for trends (agreement of the votes), (1 - ADX/25) for sideways,
   multiplied by 0.5 when a higher timeframe trend is given and points the other way.
   It is a measure of agreement between indicators, NOT a probability of any price move.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TRENDS = ("bullish", "bearish", "sideways", "uncertain")
VOLATILITY = ("high", "low", "expansion", "compression", "normal")
LABELS = (
    "strong_uptrend",
    "weak_uptrend",
    "strong_downtrend",
    "weak_downtrend",
    "sideways",
    "high_volatility",
    "low_volatility",
    "uncertain",
)


@dataclass(frozen=True)
class Regime:
    trend: str  # bull | bear | sideways | unknown (kept for the simple callers)
    volatility: str  # high | normal | low | unknown
    atr_pct: float | None
    atr_pct_rank: float | None


@dataclass
class Classification:
    label: str
    confidence: float
    score: int = 0
    adx: float | None = None
    volatility_rank: float | None = None
    evidence: dict[str, int] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)
    trend: str = "uncertain"
    volatility: str = "normal"


def _vol_rank(df: pd.DataFrame, lookback: int = 100) -> float | None:
    atr_pct = (df["atr14"] / df["close"]).dropna()
    if len(atr_pct) < 20:
        return None
    window = atr_pct.iloc[-lookback:]
    return float((window < atr_pct.iloc[-1]).mean())


def _vol_state(df: pd.DataFrame, rank: float | None, bars: int = 10) -> str:
    if rank is not None and rank >= 0.9:
        return "high"
    if rank is not None and rank <= 0.1:
        return "low"
    atr_pct = df["atr14"] / df["close"]
    if len(atr_pct) <= bars or pd.isna(atr_pct.iloc[-1 - bars]) or atr_pct.iloc[-1 - bars] <= 0:
        return "normal"
    change = float(atr_pct.iloc[-1] / atr_pct.iloc[-1 - bars])
    return "expansion" if change >= 1.25 else "compression" if change <= 0.8 else "normal"


def classify(df: pd.DataFrame, higher_trend: str | None = None, slope_bars: int = 10) -> Classification:
    if len(df) < 200 or pd.isna(df["ema200"].iloc[-1]) or pd.isna(df["adx"].iloc[-1]):
        return Classification("uncertain", 0.0, conflicts=["insufficient_data"])
    last = df.iloc[-1]
    rank = _vol_rank(df)
    slope = df["ema50"].iloc[-1] - df["ema50"].iloc[-1 - slope_bars]
    structure = 0
    if bool(last.get("higher_high")) and bool(last.get("higher_low")):
        structure = 1
    elif bool(last.get("lower_high")) and bool(last.get("lower_low")):
        structure = -1
    votes = {
        "close_vs_ema200": 1 if last["close"] > last["ema200"] else -1,
        "ema50_vs_ema200": 1 if last["ema50"] > last["ema200"] else -1,
        "ema20_vs_ema50": 1 if last["ema20"] > last["ema50"] else -1,
        "ema50_slope": 1 if slope > 0 else -1,
        "structure": structure,
    }
    score = int(sum(votes.values()))
    adx_v = float(last["adx"])
    conflicts = [k for k, v in votes.items() if v != 0 and np.sign(v) != np.sign(score) and score != 0]

    if score >= 3 and adx_v >= 25:
        label = "strong_uptrend"
    elif score >= 2 and adx_v >= 18:
        label = "weak_uptrend"
    elif score <= -3 and adx_v >= 25:
        label = "strong_downtrend"
    elif score <= -2 and adx_v >= 18:
        label = "weak_downtrend"
    elif adx_v < 18:
        label = "sideways"
    else:
        label = "uncertain"
        conflicts.append("adx_trending_but_votes_split")

    trend = {
        "strong_uptrend": "bullish",
        "weak_uptrend": "bullish",
        "strong_downtrend": "bearish",
        "weak_downtrend": "bearish",
        "sideways": "sideways",
    }.get(label, "uncertain")
    volatility = _vol_state(df, rank)

    if label == "sideways":
        confidence = max(0.0, 1 - adx_v / 25)
    elif label == "uncertain":
        confidence = 0.0
    else:
        confidence = abs(score) / 5

    if rank is not None and rank >= 0.9:
        label = "high_volatility"
    elif rank is not None and rank <= 0.1 and label in ("sideways", "uncertain"):
        label = "low_volatility"

    if higher_trend in ("bull", "bear"):
        direction = "bull" if score > 0 else "bear" if score < 0 else None
        if direction and direction != higher_trend:
            confidence *= 0.5
            conflicts.append("higher_timeframe_disagrees")
    return Classification(label, round(confidence, 3), score, adx_v, rank, votes, conflicts, trend, volatility)


def detect(df: pd.DataFrame, slope_bars: int = 10, lookback: int = 100) -> Regime:
    """Simple trend/volatility view used by older callers and the diagnosis command."""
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
    rank = _vol_rank(df, lookback)
    if rank is None:
        return Regime(trend, "unknown", None, None)
    vol = "high" if rank >= 0.8 else "low" if rank <= 0.2 else "normal"
    current = float((df["atr14"] / df["close"]).iloc[-1])
    return Regime(trend, vol, current if np.isfinite(current) else None, rank)
