"""More indicators (spec module 3). Formulas documented per function; all causal unless stated otherwise."""

import numpy as np
import pandas as pd

from vektor.modules.analysis.indicators import _wilder, ema, rsi, true_range, volume_ratio


def sma(values: pd.Series, n: int) -> pd.Series:
    return values.astype(float).rolling(n).mean()


def adx(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.DataFrame:
    """Wilder's Directional Movement: +DI, -DI and ADX (Wilder-smoothed DX)."""
    h, lo = high.astype(float).to_numpy(), low.astype(float).to_numpy()
    up = np.diff(h, prepend=np.nan)
    down = -np.diff(lo, prepend=np.nan)
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(high, low, close).to_numpy()
    atr_w = _wilder(tr, n, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = 100 * _wilder(plus_dm, n, 1) / atr_w
        minus_di = 100 * _wilder(minus_dm, n, 1) / atr_w
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
    dx = np.where(np.isnan(plus_di), np.nan, np.where(np.isfinite(dx), dx, 0.0))
    first = int(np.argmax(~np.isnan(dx))) if (~np.isnan(dx)).any() else len(dx)
    adx_v = _wilder(np.nan_to_num(dx), n, first)
    return pd.DataFrame({"plus_di": plus_di, "minus_di": minus_di, "adx": adx_v}, index=close.index)


def stoch_rsi(close: pd.Series, n: int = 14, k: int = 3, d: int = 3) -> pd.DataFrame:
    """Stochastic of RSI in 0..100; %K = SMA(k) of raw stoch, %D = SMA(d) of %K. Flat RSI -> 50."""
    r = rsi(close, n)
    lo, hi = r.rolling(n).min(), r.rolling(n).max()
    raw = (100 * (r - lo) / (hi - lo)).where(hi > lo, 50.0).where(r.notna())
    k_line = raw.rolling(k).mean()
    return pd.DataFrame({"k": k_line, "d": k_line.rolling(d).mean()}, index=close.index)


def roc(close: pd.Series, n: int = 10) -> pd.Series:
    """Rate of change in percent: (C / C[n] - 1) * 100."""
    c = close.astype(float)
    return (c / c.shift(n) - 1) * 100


def momentum(close: pd.Series, n: int = 10) -> pd.Series:
    c = close.astype(float)
    return c - c.shift(n)


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    """Middle = SMA(n); bands = middle +- k * population std; width = (upper - lower) / middle."""
    c = close.astype(float)
    mid = c.rolling(n).mean()
    std = c.rolling(n).std(ddof=0)
    upper, lower = mid + k * std, mid - k * std
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "width": (upper - lower) / mid}, index=close.index)


def hist_volatility(close: pd.Series, n: int = 30, periods_per_year: float = 365 * 24) -> pd.Series:
    """Annualised standard deviation of log returns over n periods."""
    lr = np.log(close.astype(float)).diff()
    return lr.rolling(n).std() * np.sqrt(periods_per_year)


def avg_range(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    """Average candle range (high - low) / close over n candles."""
    return ((high.astype(float) - low.astype(float)) / close.astype(float)).rolling(n).mean()


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """On-Balance Volume: cumulative volume signed by the close-to-close direction."""
    direction = np.sign(close.astype(float).diff().fillna(0.0))
    return (direction * volume.astype(float)).cumsum()


def vwap_daily(df: pd.DataFrame) -> pd.Series:
    """VWAP anchored at each UTC day with typical price (H + L + C) / 3. Needs a DatetimeIndex."""
    typical = (df["high"] + df["low"] + df["close"]).astype(float) / 3
    vol = df["volume"].astype(float)
    day = df.index.floor("D")
    return (typical * vol).groupby(day).cumsum() / vol.groupby(day).cumsum().replace(0, np.nan)


def volume_spike(volume: pd.Series, n: int = 20, factor: float = 2.0) -> pd.Series:
    return volume_ratio(volume, n) >= factor


def confirmed_swings(high: pd.Series, low: pd.Series, window: int = 3) -> pd.DataFrame:
    """Swing highs/lows placed at the bar where they are CONFIRMED (window bars after the pivot).

    A pivot must be the single extreme of +-window bars. last_swing_* carry the latest confirmed value forward,
    and higher_high / higher_low / lower_high / lower_low compare the last two confirmed swings.
    """
    h, lo = high.astype(float).to_numpy(), low.astype(float).to_numpy()
    n = len(h)
    sh, sl = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(window, n - window):
        before_h, after_h = h[i - window : i], h[i + 1 : i + window + 1]
        before_l, after_l = lo[i - window : i], lo[i + 1 : i + window + 1]
        # pivot: strictly beyond the bars before it and not exceeded by the bars after it
        # (the first bar of an equal-high plateau counts; a flat stretch does not)
        if h[i] > before_h.max() and h[i] >= after_h.max():
            sh[i + window] = h[i]
        if lo[i] < before_l.min() and lo[i] <= after_l.min():
            sl[i + window] = lo[i]
    out = pd.DataFrame({"swing_high": sh, "swing_low": sl}, index=high.index)
    out["last_swing_high"] = out["swing_high"].ffill()
    out["last_swing_low"] = out["swing_low"].ffill()
    prev_h = out["swing_high"].dropna().shift(1).reindex(out.index).ffill()
    prev_l = out["swing_low"].dropna().shift(1).reindex(out.index).ffill()
    out["higher_high"] = out["last_swing_high"] > prev_h
    out["higher_low"] = out["last_swing_low"] > prev_l
    out["lower_high"] = out["last_swing_high"] < prev_h
    out["lower_low"] = out["last_swing_low"] < prev_l
    return out


def breakout_flags(close: pd.Series, last_swing_high: pd.Series, confirm_bars: int = 3) -> pd.DataFrame:
    """breakout: the close crosses above the last confirmed swing high (as known on the previous bar).
    false_breakout: such a breakout closes back below the level within confirm_bars bars; flagged at the bar
    where it fails, so it is only known then."""
    c = close.astype(float)
    level = last_swing_high.shift(1)
    brk = (c > level) & (c.shift(1) <= level)
    false = np.zeros(len(c), dtype=bool)
    for j in np.flatnonzero(brk.to_numpy()):
        lvl = level.iloc[j]
        for k in range(1, confirm_bars + 1):
            if j + k < len(c) and c.iloc[j + k] < lvl:
                false[j + k] = True
                break
    return pd.DataFrame({"breakout": brk, "false_breakout": false}, index=c.index)


def add_extra(out: pd.DataFrame) -> pd.DataFrame:
    """Adds the module-3 indicators to a frame that already has the core ones."""
    out["ema9"] = ema(out["close"], 9)
    out["ema100"] = ema(out["close"], 100)
    out["sma20"] = sma(out["close"], 20)
    out["sma50"] = sma(out["close"], 50)
    out["sma200"] = sma(out["close"], 200)
    d = adx(out["high"], out["low"], out["close"], 14)
    out["plus_di"], out["minus_di"], out["adx"] = d["plus_di"], d["minus_di"], d["adx"]
    st = stoch_rsi(out["close"])
    out["stoch_k"], out["stoch_d"] = st["k"], st["d"]
    out["roc10"] = roc(out["close"], 10)
    bb = bollinger(out["close"])
    out["bb_mid"], out["bb_upper"], out["bb_lower"], out["bb_width"] = bb["mid"], bb["upper"], bb["lower"], bb["width"]
    out["avg_range14"] = avg_range(out["high"], out["low"], out["close"])
    out["obv"] = obv(out["close"], out["volume"])
    if isinstance(out.index, pd.DatetimeIndex):
        out["vwap"] = vwap_daily(out)
    sw = confirmed_swings(out["high"], out["low"])
    for col in ("last_swing_high", "last_swing_low", "higher_high", "higher_low", "lower_high", "lower_low"):
        out[col] = sw[col]
    return out
