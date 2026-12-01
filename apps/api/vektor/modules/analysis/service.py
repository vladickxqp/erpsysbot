"""Market analysis for the interface: facts from the exchange and computed indicators, with time and source.

Nothing here is a forecast. The regime confidence is agreement between indicators, not a probability.
"""

from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.modules.analysis.indicators import add_all, swing_levels
from vektor.modules.analysis.regime import classify, detect
from vektor.modules.marketdata import service as market
from vektor.modules.marketdata.models import MarketDataMeta

HISTORY = 400


def _num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def analyse_frame(df: pd.DataFrame, higher: pd.DataFrame | None = None) -> dict:
    """Indicators, regime and levels of the last CLOSED candle of `df`."""
    if len(df) < 30:
        return {"enough_data": False}
    f = add_all(df)
    last = f.iloc[-1]
    higher_trend = detect(add_all(higher)).trend if higher is not None and len(higher) >= 200 else None
    reg = classify(f, higher_trend=higher_trend)
    levels = swing_levels(f["high"].iloc[-150:], f["low"].iloc[-150:], window=3, count=3)
    returns = np.log(f["close"]).diff().dropna()
    if bool(last.get("higher_high")) and bool(last.get("higher_low")):
        structure = "higher_highs_higher_lows"
    elif bool(last.get("lower_high")) and bool(last.get("lower_low")):
        structure = "lower_highs_lower_lows"
    else:
        structure = "mixed"
    return {
        "enough_data": True,
        "candle_time": f.index[-1].isoformat(),
        "close": _num(last["close"]),
        "ema20": _num(last["ema20"]),
        "ema50": _num(last["ema50"]),
        "ema200": _num(last["ema200"]),
        "rsi14": _num(last["rsi14"]),
        "macd": _num(last["macd"]),
        "macd_signal": _num(last["macd_signal"]),
        "macd_hist": _num(last["macd_hist"]),
        "atr14": _num(last["atr14"]),
        "atr_pct": _num(last["atr14"] / last["close"] * 100) if last["close"] else None,
        "adx": _num(last["adx"]),
        "bb_width": _num(last["bb_width"]),
        "volatility_pct": _num(returns.iloc[-50:].std() * 100) if len(returns) >= 50 else None,
        "vol_ratio": _num(last["vol_ratio"]),
        "structure": structure,
        "regime": {
            "label": reg.label,
            "trend": reg.trend,
            "volatility": reg.volatility,
            "confidence": reg.confidence,
            "score": reg.score,
            "evidence": reg.evidence,
            "conflicts": reg.conflicts,
        },
        "levels": levels,
    }


# analysis per symbol, reused until a new closed 1h/4h candle arrives
_analysis_cache: dict[tuple, tuple[dict, dict]] = {}


def overview(db: Session, symbols: list[str] | None = None, live: bool = True) -> list[dict]:
    settings = get_settings()
    ex_id = settings.exchange
    symbols = symbols or settings.symbols
    live_prices, live_error = {}, None
    if live:
        try:
            live_prices = market.tickers(market.client(ex_id), symbols)
        except Exception as exc:  # noqa: BLE001 - the page shows that live prices are unavailable
            live_error = type(exc).__name__
    out = []
    for symbol in symbols:
        meta = db.get(MarketDataMeta, (ex_id, symbol, "1h"))
        meta4 = db.get(MarketDataMeta, (ex_id, symbol, "4h"))
        key = (ex_id, symbol, meta.last_candle_ts if meta else None, meta4.last_candle_ts if meta4 else None)
        frames = _analysis_cache.get(key)
        if frames is None:
            h1 = market.candles_frame(db, ex_id, symbol, "1h", limit=HISTORY)
            h4 = market.candles_frame(db, ex_id, symbol, "4h", limit=HISTORY)
            frames = (analyse_frame(h1, h4), analyse_frame(h4))
            if key[2] is not None:
                _analysis_cache[key] = frames
                for old in [k for k in _analysis_cache if k[:2] == key[:2] and k != key]:
                    del _analysis_cache[old]
        ticker = live_prices.get(symbol)
        ticker_error = live_error if live and ticker is None else None
        out.append(
            {
                "symbol": symbol,
                "exchange": ex_id,
                "ticker": ticker,
                "ticker_error": ticker_error,
                "h1": frames[0],
                "h4": frames[1],
                "data": {
                    "source": meta.source if meta else None,
                    "last_candle": meta.last_candle_ts.isoformat() if meta and meta.last_candle_ts else None,
                    "last_sync_at": meta.last_sync_at.isoformat() if meta else None,
                    "last_error": meta.last_error if meta else None,
                },
                "generated_at": datetime.now(UTC).isoformat(),
            }
        )
    return out
