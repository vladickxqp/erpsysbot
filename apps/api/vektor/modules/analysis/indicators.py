"""Technical indicators on closed candles. Pure functions over pandas Series; no look-ahead.

Definitions follow the common TradingView/Wilder conventions:
- EMA: alpha = 2 / (n + 1), seeded with the SMA of the first n values (first n-1 values are NaN).
- RSI and ATR: Wilder smoothing, alpha = 1 / n, seeded with the simple mean of the first n values.
- MACD: EMA(12) - EMA(26), signal = EMA(9) of MACD, histogram = MACD - signal.
"""

import numpy as np
import pandas as pd


def ema(values: pd.Series, n: int) -> pd.Series:
    arr = values.astype(float).to_numpy()
    res = np.full(len(arr), np.nan)
    if len(arr) < n:
        return pd.Series(res, index=values.index)
    alpha = 2.0 / (n + 1)
    prev = arr[:n].mean()
    res[n - 1] = prev
    for i in range(n, len(arr)):
        prev = alpha * arr[i] + (1 - alpha) * prev
        res[i] = prev
    return pd.Series(res, index=values.index)


def _wilder(values: np.ndarray, n: int, start: int) -> np.ndarray:
    """Wilder smoothing of values[start:], seeded by the mean of the first n of them."""
    res = np.full(len(values), np.nan)
    if len(values) - start < n:
        return res
    prev = values[start : start + n].mean()
    res[start + n - 1] = prev
    for i in range(start + n, len(values)):
        prev = (prev * (n - 1) + values[i]) / n
        res[i] = prev
    return res


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    c = close.astype(float).to_numpy()
    delta = np.diff(c, prepend=np.nan)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    avg_gain = _wilder(gain, n, 1)
    avg_loss = _wilder(loss, n, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        out = 100 - 100 / (1 + rs)
    out = np.where((avg_loss == 0) & ~np.isnan(avg_gain), 100.0, out)
    out = np.where((avg_gain == 0) & (avg_loss == 0), 50.0, out)
    return pd.Series(out, index=close.index)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    valid = line.dropna()
    sig = pd.Series(np.nan, index=close.index)
    if len(valid) >= signal:
        sig.loc[valid.index] = ema(valid, signal)
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.astype(float).shift(1)
    h, lo = high.astype(float), low.astype(float)
    tr = pd.concat([h - lo, (h - prev).abs(), (lo - prev).abs()], axis=1).max(axis=1)
    tr.iloc[0] = h.iloc[0] - lo.iloc[0]
    return tr


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    tr = true_range(high, low, close).to_numpy()
    return pd.Series(_wilder(tr, n, 0), index=close.index)


def volume_ratio(volume: pd.Series, n: int = 20) -> pd.Series:
    """Volume of each candle against the mean of the n candles before it (the candle itself excluded)."""
    base = volume.astype(float).shift(1).rolling(n).mean()
    return volume.astype(float) / base


def swing_levels(high: pd.Series, low: pd.Series, window: int = 5, count: int = 3) -> dict[str, list[float]]:
    """Recent swing highs (resistance) and swing lows (support): a bar that is the extreme of +-window bars.
    The last `window` bars cannot be confirmed yet and are ignored."""
    h, lo = high.astype(float).to_numpy(), low.astype(float).to_numpy()
    res, sup = [], []
    for i in range(window, len(h) - window):
        before_h, after_h = h[i - window : i], h[i + 1 : i + window + 1]
        before_l, after_l = lo[i - window : i], lo[i + 1 : i + window + 1]
        # pivot: strictly beyond the bars before it and not exceeded by the bars after it
        # (the first bar of an equal-high plateau counts; a flat stretch does not)
        if h[i] > before_h.max() and h[i] >= after_h.max():
            res.append(float(h[i]))
        if lo[i] < before_l.min() and lo[i] <= after_l.min():
            sup.append(float(lo[i]))
    return {"resistance": res[-count:][::-1], "support": sup[-count:][::-1]}


def add_all(df: pd.DataFrame) -> pd.DataFrame:
    """Columns open, high, low, close, volume -> all indicators used by strategies (see indicators_extra)."""
    out = df.copy()
    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["ema200"] = ema(out["close"], 200)
    out["rsi14"] = rsi(out["close"], 14)
    m = macd(out["close"])
    out["macd"], out["macd_signal"], out["macd_hist"] = m["macd"], m["signal"], m["hist"]
    out["atr14"] = atr(out["high"], out["low"], out["close"], 14)
    out["vol_ratio"] = volume_ratio(out["volume"], 20)
    from vektor.modules.analysis.indicators_extra import add_extra  # avoids a circular import

    return add_extra(out)
