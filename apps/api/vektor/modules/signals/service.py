"""Scanner: runs every strategy on the latest closed candles and records candidates; resolves old signals.

Idempotent: one signal per (exchange, symbol, strategy, candle). Uses only stored closed candles.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.analysis.indicators import add_all
from vektor.modules.analysis.regime import classify
from vektor.modules.marketdata import service as market
from vektor.modules.signals.models import MarketState, TradingSignal
from vektor.modules.strategy import registry

H1 = pd.Timedelta(hours=1)
SIGNAL_TTL = timedelta(hours=72)
# History given to the strategies. EMA 200 needs far more than 200 candles to settle: with 400 it still carries
# ~14 % of its starting value, enough to flip the 4h trend filter compared with the backtest.
H4_BARS, H1_BARS, M15_BARS = 1000, 600, 400


def scan_symbol(db: Session, exchange: str, symbol: str, now: datetime | None = None) -> list[TradingSignal]:
    now = now or datetime.now(UTC)
    h1 = market.candles_frame(db, exchange, symbol, "1h", limit=H1_BARS)
    h4 = market.candles_frame(db, exchange, symbol, "4h", limit=H4_BARS)
    m15 = market.candles_frame(db, exchange, symbol, "15m", limit=M15_BARS)
    if len(h1) < 210 or len(h4) < 210:
        return []
    f1, f4 = add_all(h1), add_all(h4)
    f15 = add_all(m15) if len(m15) else None
    candle_close = f1.index[-1] + H1
    if now - candle_close > timedelta(hours=2):
        return []  # data is stale: never signal on old candles
    if spike(f1):
        return []  # a bar far outside the usual range is more often a bad print than a real move
    reg = classify(f4, higher_trend=None)
    # short sides: the same strategies on the mirrored price (k / price); their levels come back as k / level
    k = float(h1["close"].iloc[-1]) ** 2
    mirrored = (add_all(_mirror(h4, k)), add_all(_mirror(h1, k)), add_all(_mirror(m15, k)) if len(m15) else None)
    created = []
    for side in ("long", "short"):
        frames = (f4, f1, f15) if side == "long" else mirrored
        for sid, module in registry.STRATEGIES.items():
            d = module.evaluate(*frames, module.Params())
            if d.action != "enter_long":
                continue
            entry, stop, take = (d.entry, d.stop, d.take) if side == "long" else (k / d.entry, k / d.stop, k / d.take)
            signal = _store_signal(
                db,
                {
                    "exchange": exchange,
                    "symbol": symbol,
                    "strategy_id": sid if side == "long" else sid + registry.SHORT,
                    "strategy_version": module.SPEC.version,
                    "timeframe": "1h",
                    "candle_time": candle_close.to_pydatetime(),
                    "direction": side,
                    "entry": Decimal(str(entry)),
                    "stop": Decimal(str(stop)),
                    "take": Decimal(str(take)),
                    "rr_after_costs": float(d.rr_after_costs or 0),
                    "regime": reg.label,
                    "regime_confidence": reg.confidence,
                    "checks": [c.__dict__ for c in d.checks],
                },
            )
            if signal is not None:
                created.append(signal)
    return created


SPIKE_ATR = 6.0


def spike(f1: pd.DataFrame) -> bool:
    """The last closed hour spans more than SPIKE_ATR times the usual range (ATR of the hours before)."""
    if len(f1) < 20:
        return False
    last, atr = f1.iloc[-1], f1["atr14"].iloc[-2]
    return bool(atr and not pd.isna(atr) and (last["high"] - last["low"]) > SPIKE_ATR * atr)


def _mirror(df: pd.DataFrame, k: float) -> pd.DataFrame:
    out = df.copy()
    out["open"], out["close"] = k / df["open"], k / df["close"]
    out["high"], out["low"] = k / df["low"], k / df["high"]
    return out


def _store_signal(db: Session, row: dict) -> TradingSignal | None:
    result = db.execute(insert(TradingSignal).values(row).on_conflict_do_nothing().returning(TradingSignal.id)).first()
    return db.get(TradingSignal, result[0]) if result else None


def market_state(db: Session, exchange: str, symbol: str) -> str:
    """The 4h market state as "trend/volatility" (e.g. bullish/compression), from closed candles."""
    h4 = market.candles_frame(db, exchange, symbol, "4h", limit=H4_BARS)
    if len(h4) < 210:
        return "uncertain/normal"
    reg = classify(add_all(h4).iloc[-260:])
    return f"{reg.trend}/{reg.volatility}"


def worth_reporting(old: str, new: str) -> bool:
    """A change of trend, or volatility becoming or ceasing to be high. Smaller shifts would only be noise."""
    (old_trend, old_vol), (new_trend, new_vol) = old.split("/"), new.split("/")
    return old_trend != new_trend or (old_vol == "high") != (new_vol == "high")


def track_states(db: Session, exchange: str, symbols: list[str], now: datetime | None = None) -> list[tuple]:
    """Store each pair's market state and tell the admin once when it changed. Returns the reported changes."""
    from vektor.modules.admin.service import admin_id
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import notify

    now = now or datetime.now(UTC)
    changes = []
    for symbol in symbols:
        state = market_state(db, exchange, symbol)
        row = db.get(MarketState, (exchange, symbol))
        if row is None:
            db.add(MarketState(exchange=exchange, symbol=symbol, state=state, since=now))
        elif row.state != state:
            if worth_reporting(row.state, state):
                changes.append((symbol, row.state, state))
            row.state, row.since = state, now
    owner = admin_id(db)
    if changes and owner is not None:
        notify(db, owner, "regime", texts.regime_changed(texts.locale(db, owner), changes))
    return changes


# entry conditions per (symbol, strategy), reused until a new closed 1h candle arrives
_readiness_cache: dict[tuple, list[dict]] = {}


def readiness(db: Session, exchange: str, symbol: str, strategy_ids: list[str]) -> dict[str, list[dict]]:
    """Which entry conditions each strategy sees right now (the decision inspector for the overview)."""
    from vektor.modules.marketdata.models import MarketDataMeta

    meta = db.get(MarketDataMeta, (exchange, symbol, "1h"))
    stamp = meta.last_candle_ts if meta else None
    out, frames = {}, None
    for sid in strategy_ids:
        module = registry.STRATEGIES.get(sid)
        if module is None:
            continue
        key = (exchange, symbol, sid, stamp)
        if key not in _readiness_cache:
            if frames is None:
                h1 = market.candles_frame(db, exchange, symbol, "1h", limit=H1_BARS)
                h4 = market.candles_frame(db, exchange, symbol, "4h", limit=H4_BARS)
                m15 = market.candles_frame(db, exchange, symbol, "15m", limit=M15_BARS)
                if len(h1) < 210 or len(h4) < 210:
                    return {}
                frames = (add_all(h4), add_all(h1), add_all(m15) if len(m15) else None)
            d = module.evaluate(*frames, module.Params())
            _readiness_cache[key] = [{"name": c.name, "ok": c.ok} for c in d.checks]
            for old in [k for k in _readiness_cache if k[:3] == key[:3] and k != key]:
                del _readiness_cache[old]
        out[sid] = _readiness_cache[key]
    return out


def combo_checks(db: Session, exchange: str, symbol: str, strategy_id: str) -> list[dict]:
    """Entry conditions of one strategy side on one coin right now; a short side is judged on the mirrored price,
    exactly as the scanner does. Cached per closed hour like readiness()."""
    from vektor.modules.marketdata.models import MarketDataMeta

    base, side = registry.split(strategy_id)
    module = registry.STRATEGIES.get(base)
    if module is None:
        return []
    meta = db.get(MarketDataMeta, (exchange, symbol, "1h"))
    key = (exchange, symbol, strategy_id, meta.last_candle_ts if meta else None)
    if key not in _readiness_cache:
        h1 = market.candles_frame(db, exchange, symbol, "1h", limit=H1_BARS)
        h4 = market.candles_frame(db, exchange, symbol, "4h", limit=H4_BARS)
        m15 = market.candles_frame(db, exchange, symbol, "15m", limit=M15_BARS)
        if len(h1) < 210 or len(h4) < 210:
            return []
        if side == "short":
            k = float(h1["close"].iloc[-1]) ** 2
            h1, h4, m15 = _mirror(h1, k), _mirror(h4, k), _mirror(m15, k) if len(m15) else m15
        d = module.evaluate(add_all(h4), add_all(h1), add_all(m15) if len(m15) else None, module.Params())
        _readiness_cache[key] = [{"name": c.name, "ok": c.ok} for c in d.checks]
        for old in [k2 for k2 in _readiness_cache if k2[:3] == key[:3] and k2 != key]:
            del _readiness_cache[old]
    return _readiness_cache[key]


def resolve_open(db: Session, exchange: str, now: datetime | None = None) -> int:
    """Mark open signals as hit_take / hit_stop / expired using the 15m candles after the signal (stop first)."""
    now = now or datetime.now(UTC)
    n = 0
    for sig in db.scalars(
        select(TradingSignal).where(TradingSignal.exchange == exchange, TradingSignal.status == "open")
    ):
        bars = market.candles_frame(db, exchange, sig.symbol, "15m", start=sig.candle_time)
        stop, take, entry = float(sig.stop), float(sig.take), float(sig.entry)
        short = sig.direction == "short"
        for ts, bar in bars.iterrows():
            if (bar["high"] >= stop) if short else (bar["low"] <= stop):
                sig.status, sig.result_r = "hit_stop", -1.0
            elif (bar["low"] <= take) if short else (bar["high"] >= take):
                sig.status, sig.result_r = "hit_take", abs(take - entry) / abs(entry - stop)
            if sig.status != "open":
                sig.resolved_at = (ts + pd.Timedelta(minutes=15)).to_pydatetime()
                n += 1
                break
        if sig.status == "open" and now - sig.candle_time > SIGNAL_TTL:
            sig.status, sig.resolved_at = "expired", now
            n += 1
    return n


@queue.handler("signals.scan")
def scan_job(db: Session, job: Job) -> None:
    settings = get_settings()
    for symbol in settings.symbols:
        scan_symbol(db, settings.exchange, symbol)
        db.commit()
    resolve_open(db, settings.exchange)
    db.commit()
    try:
        track_states(db, settings.exchange, settings.symbols)
        db.commit()
    except Exception:  # noqa: BLE001 - a report about the market must never stop the scanner
        db.rollback()
    # fresh candidates -> let running paper bots decide
    queue.enqueue(db, "bot.tick", {}, max_attempts=1)
    db.commit()
