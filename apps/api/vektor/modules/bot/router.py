import csv
import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.jobs import queue
from vektor.modules.bot import service
from vektor.modules.bot.models import Bot, BotEvent, Position
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated, audit

router = APIRouter()


def _bot(auth: Authenticated, db: Session) -> dict:
    bot, account = service.get_or_create(db, auth.user.id)
    return {
        "mode": bot.mode,
        "budget": str(account.initial_balance),
        "currency": account.currency,
        "budget_limits": [str(service.BUDGET_MIN), str(service.BUDGET_MAX)],
        "status": bot.status,
        "status_reason": bot.status_reason,
        "strategies": bot.strategies,
        "symbols": bot.symbols,
        "risk": bot.risk,
        "risk_limits": {k: [str(lo), str(hi)] for k, (lo, hi) in service.RISK_LIMITS.items()},
        "last_tick_at": bot.last_tick_at.isoformat() if bot.last_tick_at else None,
        "live_available": False,
        "auto_manage": bot.auto_manage,
        "combos": bot.combos,
        "market": bot.market,
        "leverages": list(service.LEVERAGES),
    }


@router.get("/bot")
def get_bot(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return _bot(auth, db)


class SettingsIn(BaseModel):
    mode: Literal["paper", "demo", "live"] | None = None
    strategies: list[str] | None = Field(default=None, max_length=10)
    symbols: list[str] | None = Field(default=None, max_length=20)
    risk: dict[str, str | int | float] | None = None
    auto_manage: bool | None = None
    market: Literal["spot", "perp"] | None = None


@router.put("/bot")
def put_bot(data: SettingsIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    bot, _ = service.get_or_create(db, auth.user.id)
    if data.mode is not None:
        service.set_mode(db, bot, data.mode)
    service.update_settings(db, bot, data.strategies, data.symbols, data.risk)
    if data.market is not None and data.market != bot.market:
        if service.open_positions(db, bot.owner_id):
            from vektor.core.errors import AppError

            raise AppError("close_positions_first", 409)
        bot.market = data.market
        service.event(db, auth.user.id, "settings", f"long trades on {data.market}", market=data.market)
    if data.auto_manage is not None and data.auto_manage != bot.auto_manage:
        bot.auto_manage = data.auto_manage
        if not data.auto_manage:
            bot.combos = None  # back to plain manual choice: every selected strategy on every selected pair
        else:
            from vektor.jobs import queue

            queue.enqueue(db, "research.manage", {}, max_attempts=1)
        service.event(db, auth.user.id, "settings", f"automatic management {'on' if data.auto_manage else 'off'}")
    return _bot(auth, db)


@router.get("/bot/why")
def why(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Why the bot is not trading: what blocks it as a whole, and per combination the last signal and which entry
    conditions are met right now."""
    from vektor.modules.signals.models import TradingSignal
    from vektor.modules.signals.service import combo_checks
    from vektor.modules.strategy import registry

    bot, _ = service.get_or_create(db, auth.user.id)
    combos = bot.combos if bot.combos else [f"{s}|{p}" for s in bot.strategies for p in bot.symbols]
    exchange = get_settings().exchange
    rows = []
    for combo in combos[:24]:
        sid, symbol = combo.split("|", 1)
        last = db.scalar(
            select(TradingSignal)
            .where(TradingSignal.strategy_id == sid, TradingSignal.symbol == symbol)
            .order_by(TradingSignal.candle_time.desc())
            .limit(1)
        )
        checks = combo_checks(db, exchange, symbol, sid)
        rows.append(
            {
                "strategy": sid,
                "symbol": symbol,
                "side": registry.split(sid)[1],
                "last_signal": None
                if last is None
                else {
                    "time": last.candle_time.isoformat(),
                    "status": last.status,
                    "result_r": last.result_r,
                },
                "checks": checks,
                "met": sum(1 for c in checks if c["ok"]),
            }
        )
    rows.sort(key=lambda r: (-(r["met"] / len(r["checks"])) if r["checks"] else 0, r["symbol"]))
    held = service.open_positions(db, auth.user.id)
    return {
        "status": bot.status,
        "status_reason": bot.status_reason,
        "open_positions": len(held),
        "max_open_positions": int(bot.risk.get("max_open_positions", 1)),
        "auto_manage": bot.auto_manage,
        "rows": rows,
    }


class BudgetIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


@router.put("/bot/budget")
def put_budget(data: BudgetIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Set the bot's play-money budget (paper or demo); the exchange account itself is not touched."""
    bot, account = service.get_or_create(db, auth.user.id)
    service.set_budget(db, bot, account, data.amount)
    audit(db, auth.user.id, "bot_budget", None, f"{bot.mode}:{data.amount}")
    return _bot(auth, db)


class TestTradeIn(BaseModel):
    market: Literal["spot", "perp"] = "spot"
    side: Literal["long", "short"] = "long"


@router.post("/bot/test-trade")
def test_trade(data: TestTradeIn | None = None, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """A small check trade started by hand (paper or demo): the whole chain without waiting for a signal."""
    bot, _ = service.get_or_create(db, auth.user.id)
    data = data or TestTradeIn()
    pos = service.test_trade(db, bot, market_kind=data.market, side=data.side)
    audit(db, auth.user.id, "bot_test_trade", None)
    return _position(pos)


@router.post("/bot/positions/{position_id}/close")
def close_position(position_id: uuid.UUID, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """The owner closes one open position now; the bot keeps running."""
    bot, _ = service.get_or_create(db, auth.user.id)
    pos = db.get(Position, position_id)
    if pos is None or pos.owner_id != auth.user.id:
        raise AppError("not_found", 404)
    service.close_by_owner(db, bot, pos, datetime.now(UTC))
    audit(db, auth.user.id, "bot_close_position", None, pos.symbol)
    return _position(pos)


@router.post("/bot/{action}")
def bot_action(
    action: Literal["start", "pause", "stop", "emergency_stop", "reset_risk_lock", "go_live"],
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    bot, account = service.get_or_create(db, auth.user.id)
    if action == "go_live":
        # Live trading needs exchange keys, a strategy that passed out-of-sample tests, paper results and
        # explicit approval. None of that exists in this release, so the request is refused and recorded.
        service.event(db, auth.user.id, "status", "live trading requested and refused: not available")
        raise AppError("live_not_available", 403)
    if action == "reset_risk_lock":
        stats = service.stats(db, auth.user.id)
        from decimal import Decimal

        service.reset_risk_lock(db, bot, account, Decimal(stats["equity"]))
    else:
        service.set_status(db, bot, action)
    audit(db, auth.user.id, f"bot_{action}", None)
    return _bot(auth, db)


@router.get("/dashboard")
def dashboard(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    data = service.stats(db, auth.user.id)
    bot, account = service.get_or_create(db, auth.user.id)
    positions = []
    for p in service.open_positions(db, auth.user.id):
        row = _position(p)
        try:
            row["price"] = str(service.live_quote(p.symbol)["last"])
        except Exception:  # noqa: BLE001 - the card then shows the entry without a live price
            row["price"] = None
        row["take_on_exchange"] = bool(p.take_order_id)
        row["stop_on_exchange"] = bool(p.stop_order_id)
        positions.append(row)
    data["open_positions"] = positions
    data["strategies"], data["symbols"] = bot.strategies, bot.symbols
    data["consecutive_losses"] = account.consecutive_losses
    closed = db.scalars(
        select(Position)
        .where(Position.owner_id == auth.user.id, Position.status == "closed", Position.closed_at.is_not(None))
        .order_by(Position.closed_at)
    ).all()
    level, curve = account.initial_balance, []
    for p in closed:
        level += p.pnl or 0
        curve.append([p.closed_at.isoformat(), str(level)])
    data["equity_curve"] = curve
    from decimal import Decimal

    start = account.day_start_equity or account.initial_balance
    loss = max(Decimal(0), start - Decimal(data["equity"]))
    data["day_loss_pct"] = float(loss / start * 100) if start else 0.0
    week_start = account.week_start_equity or start
    week_loss = max(Decimal(0), week_start - Decimal(data["equity"]))
    data["week_loss_pct"] = float(week_loss / week_start * 100) if week_start else 0.0
    data["capital_floor"] = str(service.capital_floor(bot, account))
    data["health"] = _health(db, auth.user.id, bot)
    from vektor.modules.signals.service import readiness

    data["readiness"] = []
    for symbol in bot.symbols[:3]:
        try:
            per = readiness(db, get_settings().exchange, symbol, bot.strategies[:3])
        except Exception:  # noqa: BLE001 - the card then says the conditions are unavailable
            per = {}
        for sid, checks in per.items():
            data["readiness"].append({"symbol": symbol, "strategy": sid, "checks": checks})
    data["events"] = [
        {"time": e.created_at.isoformat(), "kind": e.kind, "message": e.message, "data": e.data}
        for e in db.scalars(
            select(BotEvent).where(BotEvent.owner_id == auth.user.id).order_by(BotEvent.created_at.desc()).limit(30)
        )
    ]
    return data


@router.get("/performance")
def performance_view(days: int | None = None, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Health of the trading on the bot's own closed trades: expectancy in R, costs, excursions, drawdown time."""
    from vektor.modules.bot import performance

    return performance.as_json(performance.report(db, auth.user.id, days=days if days and days > 0 else None))


@router.get("/bot/expectations")
def expectations(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """What to expect from the combinations the bot trades (tested numbers) next to its own closed trades."""
    from vektor.modules.bot import expect

    bot = db.scalar(select(Bot).where(Bot.owner_id == auth.user.id))
    return {"combos": [], "portfolio": None} if bot is None else expect.report(db, bot)


@router.get("/bot/live")
def live(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Current prices of the open positions, for the cards that refresh every few seconds."""
    out = []
    for p in service.open_positions(db, auth.user.id):
        try:
            price = str(service.live_quote(p.symbol)["last"])
        except Exception:  # noqa: BLE001 - the card keeps its last price
            price = None
        out.append({"id": str(p.id), "price": price})
    return out


@router.get("/bot/events")
def events(
    kind: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    q = select(BotEvent).where(BotEvent.owner_id == auth.user.id)
    if kind:
        q = q.where(BotEvent.kind == kind)
    return [
        {"time": e.created_at.isoformat(), "kind": e.kind, "message": e.message, "data": e.data}
        for e in db.scalars(q.order_by(BotEvent.created_at.desc()).limit(limit))
    ]


def _health(db: Session, owner_id, bot) -> dict:
    """Signs of life for the overview: worker heartbeat, freshness of the data, exchange key, Telegram."""
    from vektor.modules.admin.models import Heartbeat
    from vektor.modules.exchange.models import ExchangeCredential
    from vektor.modules.marketdata.models import MarketDataMeta
    from vektor.modules.notify.models import TelegramLink
    from vektor.modules.notify.service import configured

    hb = db.get(Heartbeat, "worker")
    exchange = get_settings().exchange
    meta = db.get(MarketDataMeta, (exchange, bot.symbols[0], "15m")) if bot.symbols else None
    key = db.get(ExchangeCredential, (owner_id, "demo")) if bot.mode == "demo" else None
    return {
        "worker_beat": hb.beat_at.isoformat() if hb else None,
        "uptime_3d": queue.uptime(db),
        "data_candle": meta.last_candle_ts.isoformat() if meta and meta.last_candle_ts else None,
        "data_error": meta.last_error if meta else None,
        "data_synced": meta.last_sync_at.isoformat() if meta else None,
        "exchange": None
        if bot.mode == "paper"
        else {
            "connected": key is not None and not key.last_error,
            "verified_at": key.verified_at.isoformat() if key and key.verified_at else None,
            "error": key.last_error if key else "missing",
        },
        "telegram": {"configured": configured(), "linked": db.get(TelegramLink, owner_id) is not None},
    }


def _position(p: Position) -> dict:
    pct = None
    if p.pnl is not None:
        base = (p.margin or 0) + p.entry_fee if p.market == "perp" else p.qty * p.entry_price + p.entry_fee
        pct = float(p.pnl / base * 100) if base else None
    return {
        "id": str(p.id),
        "mode": p.mode,
        "symbol": p.symbol,
        "strategy": p.strategy_id,
        "strategy_version": p.strategy_version,
        "status": p.status,
        "qty": str(p.qty),
        "entry_price": str(p.entry_price),
        "exit_price": str(p.exit_price) if p.exit_price is not None else None,
        "stop": str(p.stop),
        "take": str(p.take),
        "fees": str(p.entry_fee + (p.exit_fee or 0)),
        "initial_risk": str(p.initial_risk),
        "pnl": str(p.pnl) if p.pnl is not None else None,
        "pnl_pct": pct,
        "regime": p.regime,
        "opened_at": p.opened_at.isoformat(),
        "closed_at": p.closed_at.isoformat() if p.closed_at else None,
        "exit_reason": p.exit_reason,
        "market": p.market,
        "side": p.side,
        "leverage": p.leverage,
        "margin": str(p.margin) if p.margin is not None else None,
        "liquidation": str(p.liquidation) if p.liquidation is not None else None,
    }


def _trades_query(auth, symbol, strategy, start, end, with_open=False):
    states = ("closed", "open") if with_open else ("closed",)
    q = select(Position).where(Position.owner_id == auth.user.id, Position.status.in_(states))
    if symbol:
        q = q.where(Position.symbol == symbol)
    if strategy:
        q = q.where(Position.strategy_id == strategy)
    if start:
        q = q.where(Position.closed_at >= start)
    if end:
        q = q.where(Position.closed_at < end)
    return q.order_by(Position.closed_at.desc().nulls_first())


@router.get("/trades")
def trades(
    symbol: str | None = None,
    strategy: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    with_open: bool = False,
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    q = _trades_query(auth, symbol, strategy, start, end, with_open)
    return [_position(p) for p in db.scalars(q.limit(1000))]


@router.get("/trades.csv")
def trades_csv(
    symbol: str | None = None,
    strategy: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    rows = [_position(p) for p in db.scalars(_trades_query(auth, symbol, strategy, start, end))]
    buf = io.StringIO()
    fields = [
        "closed_at",
        "opened_at",
        "mode",
        "symbol",
        "strategy",
        "strategy_version",
        "qty",
        "entry_price",
        "exit_price",
        "stop",
        "take",
        "fees",
        "pnl",
        "pnl_pct",
        "exit_reason",
        "regime",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        # neutralise spreadsheet formulas in text cells
        writer.writerow(
            {
                k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" and k not in ("pnl", "pnl_pct") else v)
                for k, v in r.items()
            }
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vektor-trades.csv"'},
    )
