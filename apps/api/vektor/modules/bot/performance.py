"""How healthy is the trading, measured on the bot's own closed trades (check trades excluded).

R = result / planned risk of the trade, so trades with different stops compare. Everything is computed from stored
positions and their signals; nothing is estimated.
"""

import math
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.modules.bot.models import PaperAccount, Position
from vektor.modules.signals.models import TradingSignal

TEST = "test"


def _f(v) -> float:
    return float(v) if v is not None else 0.0


def trade_rows(db: Session, owner_id: uuid.UUID, since: datetime | None = None) -> list[Position]:
    q = select(Position).where(Position.owner_id == owner_id, Position.status == "closed", Position.strategy_id != TEST)
    if since is not None:
        q = q.where(Position.closed_at >= since)
    return list(db.scalars(q.order_by(Position.closed_at)))


def excursions_r(p: Position) -> tuple[float | None, float | None]:
    """Best (MFE) and worst (MAE) price reached while open, in R (distance to the stop = 1 R)."""
    per_unit = abs(_f(p.entry_price) - _f(p.stop))
    if not per_unit or p.mfe is None or p.mae is None:
        return None, None
    sign = -1 if p.side == "short" else 1
    return sign * (_f(p.mfe) - _f(p.entry_price)) / per_unit, sign * (_f(p.mae) - _f(p.entry_price)) / per_unit


def drawdown_days(points: list[tuple[datetime, float]], now: datetime) -> tuple[float, float]:
    """(days below the last equity high now, longest such stretch) from an equity series after each trade."""
    if not points:
        return 0.0, 0.0
    peak, peak_at, longest = points[0][1], points[0][0], 0.0
    for at, value in points:
        if value >= peak:
            longest = max(longest, (at - peak_at).total_seconds() / 86400)
            peak, peak_at = value, at
    current = (now - peak_at).total_seconds() / 86400 if points[-1][1] < peak else 0.0
    return current, max(longest, current)


def sortino(daily: list[float]) -> float | None:
    """Mean daily return over the downside deviation, scaled to a year. None with too little history."""
    if len(daily) < 10:
        return None
    mean = sum(daily) / len(daily)
    down = math.sqrt(sum(min(r, 0.0) ** 2 for r in daily) / len(daily))
    return mean / down * math.sqrt(365) if down > 0 else None


def report(db: Session, owner_id: uuid.UUID, now: datetime | None = None, days: int | None = None) -> dict:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days) if days else None
    rows = trade_rows(db, owner_id, since)
    account = db.scalar(select(PaperAccount).where(PaperAccount.owner_id == owner_id))
    start = _f(account.initial_balance) if account else 100.0

    rs = [_f(p.pnl) / _f(p.initial_risk) for p in rows if p.initial_risk]
    fees = sum(_f(p.entry_fee) + _f(p.exit_fee) for p in rows)
    gross_profit = sum(_f(p.pnl) + _f(p.entry_fee) + _f(p.exit_fee) for p in rows if _f(p.pnl) > 0)
    # slippage: the entry against the signal's price, in the trade's disadvantage (positive = paid more)
    slips = []
    for p in rows:
        sig = db.get(TradingSignal, p.signal_id) if p.signal_id else None
        if sig is not None and sig.entry:
            sign = -1 if p.side == "short" else 1
            slips.append(sign * (_f(p.entry_price) - _f(sig.entry)) / _f(sig.entry) * 100)
    mfe = [x for x in (excursions_r(p)[0] for p in rows) if x is not None]
    mae = [x for x in (excursions_r(p)[1] for p in rows) if x is not None]
    winners_mfe = [excursions_r(p)[0] for p in rows if _f(p.pnl) > 0 and excursions_r(p)[0]]
    kept = [
        (_f(p.pnl) / _f(p.initial_risk)) / m
        for p, m in ((p, excursions_r(p)[0]) for p in rows)
        if _f(p.pnl) > 0 and m and p.initial_risk
    ]

    equity, points, by_day = start, [], {}
    for p in rows:
        equity += _f(p.pnl)
        points.append((p.closed_at, equity))
        by_day[p.closed_at.date()] = equity
    daily, prev = [], start
    if rows:
        day = rows[0].closed_at.date()
        while day <= now.date():
            value = by_day.get(day, prev)
            daily.append((value - prev) / prev if prev else 0.0)
            prev = value
            day += timedelta(days=1)
    in_dd, longest_dd = drawdown_days(points, now)
    gain = sum(r for r in rs if r > 0)
    loss = -sum(r for r in rs if r < 0)
    return {
        "trades": len(rows),
        "period_days": days,
        "expectancy_r": sum(rs) / len(rs) if rs else None,
        "win_rate": sum(1 for r in rs if r > 0) / len(rs) * 100 if rs else None,
        "profit_factor": gain / loss if loss else None,
        "total_r": sum(rs) if rs else 0.0,
        "fees": fees,
        "fee_share_of_gross": fees / gross_profit * 100 if gross_profit else None,
        "slippage_pct_avg": sum(slips) / len(slips) if slips else None,
        "mfe_r_avg": sum(mfe) / len(mfe) if mfe else None,
        "mae_r_avg": sum(mae) / len(mae) if mae else None,
        "winners_kept_of_mfe": sum(kept) / len(kept) if kept else None,
        "winners_mfe_r_avg": sum(winners_mfe) / len(winners_mfe) if winners_mfe else None,
        "sortino": sortino(daily),
        "days_in_drawdown": in_dd,
        "longest_drawdown_days": longest_dd,
        "targets": {"expectancy_r": 0.15, "fee_share_of_gross": 15.0, "sortino": 1.5, "longest_drawdown_days": 45},
    }


def as_json(r: dict) -> dict:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()}
