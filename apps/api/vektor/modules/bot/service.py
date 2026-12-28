"""Bot control and the trading engine.

Every entry goes signal -> Risk Manager -> fill. Two modes:
- paper: simulated fills at live prices (ask plus slippage, taker fee), stops checked before targets per 15m candle.
- demo: the same decisions, but orders go to Bybit Demo Trading (play money). The stop-loss rests on the exchange
  as a conditional order so a sleeping server cannot leave a position unprotected; targets, strategy and time exits
  are market sells. Amounts and fees come from the exchange's fill reports. The bot's budget is its own ledger
  (100 USDT), not the demo account's balance.
Live trading is not available in this release.
"""

import hashlib
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.errors import AppError
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.analysis.indicators import add_all
from vektor.modules.bot.models import Bot, BotEvent, PaperAccount, Position
from vektor.modules.marketdata import service as market
from vektor.modules.marketdata.models import Instrument as InstrumentRow
from vektor.modules.risk.manager import (
    AccountState,
    Instrument,
    Market,
    Proposal,
    RiskSettings,
    approve,
    lock_state,
)
from vektor.modules.signals.models import TradingSignal
from vektor.modules.signals.service import H1_BARS, H4_BARS
from vektor.modules.strategy import registry

D = Decimal
MODES = ("paper", "demo")
M15 = timedelta(minutes=15)
FEE = D("0.001")
SLIP = D("0.0005")
RISK_LIMITS = {  # name: (min, max) — what the interface lets a user choose
    "risk_per_trade": (D("0.001"), D("0.02")),
    "max_open_positions": (1, 6),
    "max_per_side": (1, 3),
    "daily_loss_limit": (D("0.005"), D("0.05")),
    "weekly_loss_limit": (D("0.01"), D("0.15")),
    "max_drawdown": (D("0.02"), D("0.30")),
    "reserve": (D("0.10"), D("0.90")),
    "max_consecutive_losses": (1, 10),
    "capital_floor": (D("0.50"), D("0.95")),
    "max_leverage": (1, 100),
}
DEFAULT_RISK = {
    "risk_per_trade": "0.005",
    "max_open_positions": 1,
    "max_per_side": 3,
    "daily_loss_limit": "0.015",
    "weekly_loss_limit": "0.04",
    "max_drawdown": "0.10",
    "reserve": "0.30",
    "max_consecutive_losses": 3,
    "capital_floor": "0.80",
    "max_leverage": 1,
}
SIGNAL_MAX_AGE = timedelta(minutes=90)
QUOTES_MAX_AGE = 30.0  # seconds; a long round with many bots fetches fresh prices in between
ERROR_REPEAT = timedelta(hours=1)
HALTED = ("emergency stop", "capital floor reached")  # stop reasons after which nothing may stay open
SLIPPAGE_WARN = D("1.5")  # actual risk after the fill above 1.5x the planned risk is reported
EXIT_MARK = "cid:"  # exit_order_id holds our client id while a market sell is on its way
TEST = "test"  # strategy id of a check trade started by hand
TEST_HOLD = timedelta(minutes=15)
TEST_STOP, TEST_TAKE, TEST_RISK = D("0.01"), D("0.02"), D("0.001")

Quote = Callable[[str], dict]  # symbol -> {"bid", "ask", "last", "quote_volume"}

log = logging.getLogger("vektor.bot")


def live_quote(symbol: str) -> dict:
    return market.ticker(market.client(), symbol)


NOTIFIED = {"entry", "exit", "risk", "error", "status"}


def telegram_text(db: Session, owner_id: uuid.UUID, kind: str, message: str, data: dict) -> str:
    """The same event, written for a person in their interface language."""
    from vektor.modules.notify import texts

    loc = texts.locale(db, owner_id)
    t = texts.T[loc]
    pos = db.get(Position, uuid.UUID(data["position"])) if data.get("position") else None
    if kind == "entry" and pos is not None and pos.status == "open":
        return texts.entry(pos, loc)
    if kind == "exit" and pos is not None and pos.status == "closed":
        account = db.scalar(select(PaperAccount).where(PaperAccount.owner_id == owner_id))
        return texts.exit_(pos, loc, capital=equity(db, account, {}) if account else None)
    if kind == "status" and data.get("status") in t["status"]:
        bot = db.scalar(select(Bot).where(Bot.owner_id == owner_id))
        return texts.status_msg(loc, data["status"], bot.mode if bot else None)
    if kind == "status" and data.get("mode") in t["mode"]:
        return texts.mode_msg(loc, data["mode"])
    if kind == "risk" and data.get("lock"):
        return texts.risk_msg(loc, str(data["lock"]).split(":")[0])
    if kind == "error":
        return texts.error_msg(loc, message)
    return texts.esc(message)


def event(db: Session, owner_id: uuid.UUID, kind: str, message: str, **data) -> None:
    db.add(BotEvent(owner_id=owner_id, kind=kind, message=message, data=data))
    if kind == "error":
        from vektor.modules.notify.models import Notification

        text = telegram_text(db, owner_id, kind, message, data)
        recent = db.scalar(
            select(Notification.id).where(
                Notification.owner_id == owner_id,
                Notification.text == text[:3500],
                Notification.created_at > datetime.now(UTC) - ERROR_REPEAT,
            )
        )
        if recent is not None:
            return  # the same problem was reported less than an hour ago
    if kind in NOTIFIED:
        from vektor.modules.notify.service import notify  # imported late: notify uses the bot for commands

        notify(db, owner_id, kind, telegram_text(db, owner_id, kind, message, data))


def executor_for(db: Session, bot: Bot):
    """None for paper; a Bybit Demo Trading executor for demo. Tests replace this function."""
    if bot.mode != "demo":
        return None
    from vektor.modules.exchange import service as keys
    from vektor.modules.exchange.models import ExchangeCredential
    from vektor.modules.execution.bybit import BybitExecutor

    row = db.get(ExchangeCredential, (bot.owner_id, "demo"))
    if row is None:
        raise AppError("demo_key_missing", 409)
    return BybitExecutor(keys.private_client(row.exchange, "demo", *keys.unseal(row)))


PERP_FEE = D("0.00055")
FUNDING_HOURS = (0, 8, 16)


def funding_rate(db: Session, exchange: str, symbol: str, at: datetime) -> Decimal | None:
    from vektor.modules.marketdata.models import DerivativesMetric

    row = db.get(DerivativesMetric, (exchange, symbol, "funding", at))
    return row.value if row is not None else None


LEVERAGES = (1, 2, 3, 5, 10, 15, 20, 25, 50, 100)  # the ceilings offered in the interface


def perp_executor_for(base, side: str, leverage: int = 1):
    """A futures executor on the same exchange connection. Tests replace this function."""
    from vektor.modules.execution.bybit_perp import BybitPerpExecutor

    return BybitPerpExecutor(base.ex, side=side, leverage=leverage)


def ex_for(pos: Position, base):
    """The executor that manages this position: the spot one, or a futures one in the position's direction."""
    if base is None or pos.market != "perp":
        return base
    return perp_executor_for(base, pos.side, pos.leverage)


def _sign(pos: Position) -> int:
    return -1 if pos.side == "short" else 1


def set_mode(db: Session, bot: Bot, mode: str) -> Bot:
    if mode not in MODES:
        raise AppError("live_not_available" if mode == "live" else "invalid_mode", 403 if mode == "live" else 422)
    if mode == bot.mode:
        return bot
    if open_positions(db, bot.owner_id) or _opening(db, bot.owner_id):
        raise AppError("close_positions_first", 409)
    if mode == "demo":
        from vektor.modules.exchange.models import ExchangeCredential

        if db.get(ExchangeCredential, (bot.owner_id, "demo")) is None:
            raise AppError("demo_key_missing", 409)
    bot.mode = mode
    if bot.status == "RUNNING":
        bot.status, bot.status_reason = "STOPPED", f"mode changed to {mode}"
    event(db, bot.owner_id, "status", f"mode -> {mode}", mode=mode)
    return bot


def get_or_create(db: Session, owner_id: uuid.UUID) -> tuple[Bot, PaperAccount]:
    bot = db.scalar(select(Bot).where(Bot.owner_id == owner_id))
    account = db.scalar(select(PaperAccount).where(PaperAccount.owner_id == owner_id))
    if bot is None:
        bot = Bot(
            owner_id=owner_id,
            mode="paper",
            status="STOPPED",
            strategies=list(registry.STRATEGIES),
            symbols=list(get_settings().symbols),
            risk=dict(DEFAULT_RISK),
        )
        db.add(bot)
    elif any(k not in bot.risk for k in DEFAULT_RISK):
        bot.risk = {**DEFAULT_RISK, **bot.risk}  # settings added in later versions get their defaults
    if account is None:
        start = D("100")
        account = PaperAccount(
            owner_id=owner_id, initial_balance=start, cash=start, peak_equity=start, day_start_equity=start
        )
        db.add(account)
    db.flush()
    return bot, account


START_BALANCE = D("3000")  # play money of an account that registers itself


def start_for_new_account(db: Session, owner_id: uuid.UUID) -> None:
    """Every new account gets a running paper bot. The admin's own bot is set up by hand and never touched.

    It trades by the same limits as the admin's bot, so the results can be compared.
    """
    from vektor.modules.admin.service import admin_id
    from vektor.modules.research import manage

    admin = admin_id(db)
    if owner_id == admin or db.scalar(select(Bot.id).where(Bot.owner_id == owner_id)) is not None:
        return
    bot, account = get_or_create(db, owner_id)
    model = db.scalar(select(Bot).where(Bot.owner_id == admin))
    if model is not None:
        bot.risk = {**DEFAULT_RISK, **{k: v for k, v in model.risk.items() if k in DEFAULT_RISK}}
        bot.market = model.market
    account.initial_balance = account.cash = account.peak_equity = account.day_start_equity = START_BALANCE
    bot.auto_manage = True
    manage.sync_bots(db, only=bot)
    bot.status = "RUNNING"
    event(db, owner_id, "status", "new account -> RUNNING", status="RUNNING")


def shared_quotes(quote: Quote) -> Quote:
    """One price request per coin for all bots of a round, however many accounts there are."""
    seen: dict[str, dict | Exception] = {}
    tries: dict[str, int] = {}

    def get(symbol: str) -> dict:
        known = seen.get(symbol)
        if isinstance(known, dict):
            return known
        if known is not None and tries[symbol] >= 2:  # failed twice in this round: do not wait again for every bot
            raise known
        tries[symbol] = tries.get(symbol, 0) + 1
        try:
            seen[symbol] = quote(symbol)
        except Exception as exc:  # noqa: BLE001 - remembered for the other bots and passed on
            seen[symbol] = exc
            raise
        return seen[symbol]

    return get


def risk_settings(bot: Bot) -> RiskSettings:
    r = bot.risk
    return RiskSettings(
        risk_per_trade=D(str(r["risk_per_trade"])),
        max_open_positions=int(r["max_open_positions"]),
        max_per_side=int(r.get("max_per_side", DEFAULT_RISK["max_per_side"])),
        daily_loss_limit=D(str(r["daily_loss_limit"])),
        weekly_loss_limit=D(str(r.get("weekly_loss_limit", DEFAULT_RISK["weekly_loss_limit"]))),
        max_drawdown=D(str(r["max_drawdown"])),
        reserve=D(str(r["reserve"])),
        max_consecutive_losses=int(r["max_consecutive_losses"]),
        max_leverage=int(r.get("max_leverage", 1)),
        fee_rate=FEE,
        slippage_rate=SLIP,
    )


def update_settings(
    db: Session, bot: Bot, strategies: list[str] | None, symbols: list[str] | None, risk: dict | None
) -> Bot:
    if strategies is not None:
        unknown = set(strategies) - set(registry.STRATEGIES)
        if unknown or not strategies:
            raise AppError("invalid_strategies", 422, extra={"unknown": sorted(unknown)})
        bot.strategies = list(dict.fromkeys(strategies))
    if symbols is not None:
        unknown = set(symbols) - set(get_settings().symbols)
        if unknown or not symbols:
            raise AppError("invalid_symbols", 422, extra={"unknown": sorted(unknown)})
        bot.symbols = list(dict.fromkeys(symbols))
    if risk is not None:
        merged = dict(bot.risk)
        for key, value in risk.items():
            if key == "capital_floor_base":
                continue  # set only by a risk-lock reset, never from the form
            if key not in RISK_LIMITS:
                raise AppError("invalid_risk", 422, extra={"field": key})
            lo, hi = RISK_LIMITS[key]
            v = type(lo)(str(value)) if isinstance(lo, Decimal) else int(value)
            if not lo <= v <= hi:
                raise AppError("risk_out_of_range", 422, extra={"field": key, "min": str(lo), "max": str(hi)})
            merged[key] = str(v) if isinstance(v, Decimal) else v
        bot.risk = merged
    event(
        db, bot.owner_id, "settings", "settings changed", strategies=bot.strategies, symbols=bot.symbols, risk=bot.risk
    )
    return bot


def set_status(db: Session, bot: Bot, action: str) -> Bot:
    """start | pause | stop | emergency_stop. Live mode cannot be started in this release."""
    if action == "start":
        if bot.mode not in MODES:
            raise AppError("live_not_available", 403)
        if bot.mode == "demo":
            executor_for(db, bot)  # refuses to start without a demo key
        bot.status, bot.status_reason = "RUNNING", None
    elif action == "pause":
        bot.status, bot.status_reason = "PAUSED", "paused by user"
    elif action == "stop":
        bot.status, bot.status_reason = "STOPPED", "stopped by user"
    elif action == "emergency_stop":
        bot.status, bot.status_reason = "STOPPED", "emergency stop"
        close_all(db, bot, datetime.now(UTC))
    else:
        raise AppError("invalid_action", 422)
    event(db, bot.owner_id, "status", f"{action} -> {bot.status}", status=bot.status)
    return bot


def close_all(db: Session, bot: Bot, now: datetime, quote: Quote | None = None) -> None:
    """Sell everything the bot holds. Entries still awaiting confirmation are settled first, then sold too."""
    ex = executor_for(db, bot) if bot.mode == "demo" else None
    if ex is not None:
        _, account = get_or_create(db, bot.owner_id)
        try:
            reconcile(db, bot, ex, account, now)
        except Exception as exc:  # noqa: BLE001 - the open positions are still sold below
            event(db, bot.owner_id, "error", f"entry check before emergency exit failed: {type(exc).__name__}")
    for pos in open_positions(db, bot.owner_id):
        if ex is not None:
            try:
                exit_on_exchange(db, pos, ex_for(pos, ex), "emergency_exit", now)
            except Exception as exc:  # noqa: BLE001 - reported; exit_on_exchange put the stop back
                event(
                    db,
                    bot.owner_id,
                    "error",
                    f"emergency exit of {pos.symbol} failed: {type(exc).__name__}",
                    position=str(pos.id),
                )
            continue
        try:
            q = (quote or live_quote)(pos.symbol)
            price = D(str(q["ask"])) * (1 + SLIP) if pos.side == "short" else D(str(q["bid"])) * (1 - SLIP)
            close_position(db, pos, price, "emergency_exit", now)
        except Exception:  # noqa: BLE001 - without a price the position stays open and is reported
            event(db, bot.owner_id, "error", f"emergency exit of {pos.symbol} failed: no price", position=str(pos.id))


def close_by_owner(db: Session, bot: Bot, pos: Position, now: datetime, quote: Quote | None = None) -> None:
    """The owner closes one position by hand: the emergency exit's path, for this position only.

    The bot keeps running and the other positions are untouched. The result counts like any other trade.
    """
    if pos.status != "open" or pos.mode != bot.mode:
        raise AppError("position_not_open", 409)
    ex = executor_for(db, bot) if bot.mode == "demo" else None
    if ex is not None:
        exit_on_exchange(db, pos, ex_for(pos, ex), "manual_exit", now)
        return
    q = (quote or live_quote)(pos.symbol)
    price = D(str(q["ask"])) * (1 + SLIP) if pos.side == "short" else D(str(q["bid"])) * (1 - SLIP)
    close_position(db, pos, price, "manual_exit", now)


BUDGET_MIN, BUDGET_MAX = D("50"), D("100000")


def set_budget(db: Session, bot: Bot, account: PaperAccount, amount: Decimal) -> Decimal:
    """Paper and demo only: the bot's own ledger gets a deposit or withdrawal of the difference.

    Every reference level moves by the same amount, so the past trades keep their meaning and no limit
    (day, week, drawdown, capital floor) fires or relaxes just because money was added. Not while a trade is open:
    its risk was sized on the old budget.
    """
    if bot.mode not in ("paper", "demo"):
        raise AppError("live_not_available", 403)
    if not BUDGET_MIN <= amount <= BUDGET_MAX:
        raise AppError(
            "risk_out_of_range", 422, extra={"field": "budget", "min": str(BUDGET_MIN), "max": str(BUDGET_MAX)}
        )
    if open_positions(db, bot.owner_id):
        raise AppError("close_positions_first", 409)
    delta = amount - account.initial_balance
    if delta == 0:
        return delta
    account.initial_balance += delta
    account.cash += delta
    account.peak_equity += delta
    account.day_start_equity += delta
    if account.week_start_equity is not None:
        account.week_start_equity += delta
    if account.risk_base is not None:
        account.risk_base += delta
    if bot.risk.get("capital_floor_base"):
        bot.risk = {**bot.risk, "capital_floor_base": str(D(str(bot.risk["capital_floor_base"])) + delta)}
    event(
        db,
        bot.owner_id,
        "settings",
        f"budget {amount - delta:.2f} -> {amount:.2f} {account.currency}",
        budget=str(amount),
    )
    return delta


def reset_risk_lock(db: Session, bot: Bot, account: PaperAccount, equity: Decimal) -> None:
    """Drawdown locks need a human decision: the user accepts the loss and starts measuring from here."""
    account.peak_equity = equity
    account.consecutive_losses = 0
    bot.risk = {**bot.risk, "capital_floor_base": str(equity)}
    if bot.status == "RISK_LOCKED":
        bot.status, bot.status_reason = "STOPPED", "risk lock reset by user"
    event(db, bot.owner_id, "risk", "risk lock reset by user", equity=str(equity))


def open_positions(db: Session, owner_id: uuid.UUID) -> list[Position]:
    return list(db.scalars(select(Position).where(Position.owner_id == owner_id, Position.status == "open")))


def _opening(db: Session, owner_id: uuid.UUID) -> int:
    return len(db.scalars(select(Position.id).where(Position.owner_id == owner_id, Position.status == "opening")).all())


def equity(db: Session, account: PaperAccount, prices: dict[str, Decimal]) -> Decimal:
    total = account.cash
    for pos in open_positions(db, account.owner_id):
        price = prices.get(pos.symbol, pos.entry_price)
        if pos.market == "perp":
            total += (pos.margin or 0) + _sign(pos) * pos.qty * (price - pos.entry_price)
        else:
            total += pos.qty * price
    return total


def close_position(
    db: Session,
    pos: Position,
    price: Decimal,
    reason: str,
    when: datetime,
    fee: Decimal | None = None,
    qty: Decimal | None = None,
) -> None:
    """Book an exit. `qty` is what was really sold (the exchange rounds down to its lot step); default: all."""
    account = db.scalar(select(PaperAccount).where(PaperAccount.owner_id == pos.owner_id))
    sold = pos.qty if qty is None else min(qty, pos.qty)
    proceeds = sold * price
    if pos.market == "perp":
        fee = proceeds * PERP_FEE if fee is None else fee
        move = _sign(pos) * sold * (price - pos.entry_price)
        paid = pos.funding or 0
        account.cash += (pos.margin or 0) + move - fee - paid
        pos.pnl = move - fee - pos.entry_fee - paid
    else:
        fee = proceeds * FEE if fee is None else fee
        account.cash += proceeds - fee
        pos.pnl = proceeds - fee - (pos.qty * pos.entry_price + pos.entry_fee)
    pos.exit_price, pos.exit_fee, pos.exit_reason, pos.closed_at = price, fee, reason, when
    pos.status = "closed"
    if pos.strategy_id == TEST:
        pass  # a check trade loses its fees by design: it must not start the pause after a losing streak
    elif pos.pnl <= 0:
        account.consecutive_losses += 1
        account.last_loss_at = when
    else:
        account.consecutive_losses = 0
    event(
        db,
        pos.owner_id,
        "exit",
        f"{pos.symbol} closed: {reason}, PnL {pos.pnl:.4f}",
        position=str(pos.id),
        reason=reason,
        pnl=str(pos.pnl),
    )


def _resting(pos: Position) -> list[tuple[str, str]]:
    return [
        (oid, reason) for oid, reason in ((pos.stop_order_id, "stop_loss"), (pos.take_order_id, "take_profit")) if oid
    ]


def _merged(ex, pos: Position, fill, others: list[str]):
    """Add what a cancelled resting target had already filled: a limit target can execute in parts, and those
    contracts are gone from the position just like the ones the stop or the market order closed."""
    if not hasattr(ex, "partial_fill"):
        return fill
    parts = [fill]
    for oid in others:
        part = ex.partial_fill(pos.symbol, oid)
        if part is not None and part.qty > 0 and part.order_id != fill.order_id:
            parts.append(part)
    if len(parts) == 1:
        return fill
    qty = sum((p.qty for p in parts), D(0))
    price = sum((p.qty * p.price for p in parts), D(0)) / qty
    return type(fill)(fill.order_id, qty, price, sum((p.fee for p in parts), D(0)))


def _fired_on_exchange(db: Session, pos: Position, ex, now: datetime) -> bool:
    """If a resting order executed, cancel the other one and book the fill."""
    for oid, reason in _resting(pos):
        fired = ex.stop_fill(pos.symbol, oid)
        if fired is not None:
            others = [other for other, _ in _resting(pos) if other != oid]
            for other in others:
                ex.cancel_stop(pos.symbol, other)
            fired = _merged(ex, pos, fired, others)
            pos.exit_order_id = fired.order_id
            close_position(db, pos, fired.price, reason, now, fee=fired.fee, qty=fired.qty)
            db.commit()  # the exchange already acted: never lose this booking to a later rollback
            return True
    return False


def _prior_exit(db: Session, pos: Position, ex, now: datetime) -> bool:
    """True if an earlier market sell (crash or timeout before booking) is still working or was booked now."""
    if not (pos.exit_order_id or "").startswith(EXIT_MARK):
        return False
    prior = ex.find(pos.symbol, pos.exit_order_id[len(EXIT_MARK) :])
    if prior == "pending":
        return True
    if prior is None:
        pos.exit_order_id, pos.exit_reason = None, None  # it never reached the exchange
        return False
    pos.exit_order_id = prior.order_id
    close_position(db, pos, prior.price, pos.exit_reason or "exit", now, fee=prior.fee, qty=prior.qty)
    db.commit()
    return True


def exit_on_exchange(db: Session, pos: Position, ex, reason: str, now: datetime) -> None:
    """Cancel the resting orders, then sell at market. If one fired in the meantime, book that fill instead.

    The sell's client id is stored before the order leaves, so a crash or timeout cannot sell twice; if the sell
    fails, the stop is put back so the position is never left unprotected.
    """
    if _prior_exit(db, pos, ex, now):
        return
    take_id = pos.take_order_id
    for oid, _ in _resting(pos):
        ex.cancel_stop(pos.symbol, oid)
    if _fired_on_exchange(db, pos, ex, now):
        return
    cid = f"{pos.client_order_id[:24]}-x{int(now.timestamp()) % 100000:05d}"
    pos.exit_order_id, pos.exit_reason = EXIT_MARK + cid, reason
    pos.stop_order_id = pos.take_order_id = None
    db.commit()
    try:
        fill = ex.sell(pos.symbol, pos.qty, cid)
    except Exception as exc:
        try:
            found = ex.find(pos.symbol, cid)
        except Exception:  # noqa: BLE001 - unknown: the next tick asks again
            found = "pending"
        if found == "pending":
            event(
                db,
                pos.owner_id,
                "error",
                f"{pos.symbol} sell unconfirmed ({type(exc).__name__}); will check",
                position=str(pos.id),
            )
            return
        if found is None:
            pos.exit_order_id, pos.exit_reason = None, None
            try:
                pos.stop_order_id = ex.place_stop(pos.symbol, pos.qty, pos.stop)  # protected again
            finally:
                db.commit()
            raise
        fill = found
    if take_id:
        fill = _merged(ex, pos, fill, [take_id])
    pos.exit_order_id = fill.order_id
    close_position(db, pos, fill.price, reason, now, fee=fill.fee, qty=fill.qty)
    db.commit()


def manage(db: Session, pos: Position, now: datetime, ex=None) -> None:
    """Walk the 15m candles since the last check: stop first, then target; then strategy and time exits.

    In demo mode the exchange's stop order is checked first; a target or exit sends a market sell.
    """
    if ex is not None and (_prior_exit(db, pos, ex, now) or _fired_on_exchange(db, pos, ex, now)):
        return
    if ex is not None and not ensure_stop(db, pos, ex, now):
        return
    bars = market.candles_frame(db, pos.exchange, pos.symbol, "15m", start=pos.checked_until)
    for ts, bar in bars.iterrows():
        end = (ts + M15).to_pydatetime()
        if end > now:
            break
        settles = ts.minute == 0 and ts.hour in FUNDING_HOURS and ts.to_pydatetime() > pos.opened_at
        if pos.market == "perp" and settles:
            rate = funding_rate(db, pos.exchange, pos.symbol, ts.to_pydatetime())
            if rate is not None:  # a positive rate: longs pay, shorts receive
                pos.funding = (pos.funding or 0) + _sign(pos) * rate * pos.qty * D(str(bar["open"]))
        low, high, opn = D(str(bar["low"])), D(str(bar["high"])), D(str(bar["open"]))
        short = pos.side == "short"
        best, worst = (low, high) if short else (high, low)
        pos.mfe = (min if short else max)(pos.mfe or best, best)
        pos.mae = (max if short else min)(pos.mae or worst, worst)
        if (high >= pos.stop) if short else (low <= pos.stop):
            if ex is not None:
                exit_on_exchange(db, pos, ex, "stop_loss", now)
            else:
                fill = max(pos.stop, opn) * (1 + SLIP) if short else min(pos.stop, opn) * (1 - SLIP)
                close_position(db, pos, fill, "stop_loss", end)
            return
        if (low <= pos.take) if short else (high >= pos.take):
            if ex is not None:
                exit_on_exchange(db, pos, ex, "take_profit", now)
            else:
                close_position(db, pos, min(pos.take, opn) if short else max(pos.take, opn), "take_profit", end)
            return
        pos.checked_until = end
    reason = None
    if pos.strategy_id == TEST:
        reason = "test_done" if now - pos.opened_at >= TEST_HOLD else None
    else:
        module = registry.STRATEGIES.get(registry.split(pos.strategy_id)[0])
        if module is None:
            return
        params = module.Params()
        max_hold = getattr(params, "max_hold_hours", 0) or 0
        # same history depth as the scanner: a short window would shift EMA 200 and trigger wrong exits
        h4 = market.candles_frame(db, pos.exchange, pos.symbol, "4h", limit=H4_BARS)
        h1 = market.candles_frame(db, pos.exchange, pos.symbol, "1h", limit=H1_BARS)
        if len(h4) >= 30 and len(h1) >= 30:
            if pos.side == "short":  # the short side reads the strategy on the mirrored price, like the scanner
                from vektor.modules.signals.service import _mirror

                k = float(h1["close"].iloc[-1]) ** 2
                h4, h1 = _mirror(h4, k), _mirror(h1, k)
            reason = module.exit_signal(add_all(h4), add_all(h1), params)
        if reason is None and max_hold and now - pos.opened_at >= timedelta(hours=max_hold):
            reason = "time_exit"
    if reason and ex is not None:
        exit_on_exchange(db, pos, ex, reason, now)
    elif reason:
        last = market.candles_frame(db, pos.exchange, pos.symbol, "15m", limit=1)
        if len(last):
            close_position(db, pos, D(str(last["close"].iloc[-1])) * (1 - _sign(pos) * SLIP), reason, now)


def ensure_stop(db: Session, pos: Position, ex, now: datetime) -> bool:
    """The stop must rest on the exchange. Cancelled by hand or lost: place it again, else close the position."""
    if pos.stop_order_id and ex.order_state(pos.symbol, pos.stop_order_id) != "gone":
        return True
    base = pos.symbol.split("/")[0]
    try:
        held = ex.free(base)
    except Exception:  # noqa: BLE001 - balance unknown: leave the position as it is and look again next tick
        return False
    if held < pos.qty * D("0.98"):
        # the coins are no longer there: the stop fired long ago or they were sold by hand
        event(
            db,
            pos.owner_id,
            "error",
            f"{pos.symbol}: coins no longer on the exchange ({held} {base}); "
            "booked at the stop price, please check the exchange history",
            position=str(pos.id),
        )
        close_position(db, pos, pos.stop, "closed_outside", now)
        db.commit()
        return False
    try:
        pos.stop_order_id = ex.place_stop(pos.symbol, pos.qty, pos.stop)
        db.commit()
        event(
            db,
            pos.owner_id,
            "risk",
            f"{pos.symbol}: stop order was missing on the exchange and was placed again",
            position=str(pos.id),
        )
        return True
    except Exception as exc:  # noqa: BLE001 - without a stop the position is closed
        event(
            db,
            pos.owner_id,
            "error",
            f"{pos.symbol} stop order missing and refused ({type(exc).__name__}); selling",
            position=str(pos.id),
        )
        pos.stop_order_id = None
        exit_on_exchange(db, pos, ex, "stop_order_failed", now)
        return False


def capital_floor(bot: Bot, account: PaperAccount) -> Decimal:
    base = D(str(bot.risk.get("capital_floor_base") or account.initial_balance))
    return base * D(str(bot.risk.get("capital_floor", DEFAULT_RISK["capital_floor"])))


def complete_entry(db: Session, pos: Position, fill, ex, account: PaperAccount, now: datetime) -> bool:
    """Book the exchange fill, then rest the stop on the exchange; on futures the target rests there too.

    Spot: only the stop rests there: two full-size conditional sells (stop and target) are not linked on Bybit
    spot, so both could fire and the second would sell coins the bot does not own; the bot watches the target.
    Futures: both are reduce-only and can never open a position, so the target rests as a limit (maker fee, and it
    fills while the computer sleeps). If it cannot be placed, the bot watches the target itself as before.
    """
    pos.qty, pos.entry_price, pos.entry_fee, pos.entry_order_id = fill.qty, fill.price, fill.fee, fill.order_id
    pos.status = "open"
    if pos.market == "perp":
        pos.margin = fill.qty * fill.price / pos.leverage
        account.cash -= pos.margin + fill.fee
    else:
        account.cash -= fill.qty * fill.price + fill.fee
    db.commit()  # the coins are bought (or the contract is open): this must survive whatever happens next
    try:
        pos.stop_order_id = ex.place_stop(pos.symbol, fill.qty, pos.stop)
        db.commit()
    except Exception as exc:  # noqa: BLE001 - never keep a position without its stop: sell right away
        event(
            db,
            pos.owner_id,
            "error",
            f"{pos.symbol} stop order refused ({type(exc).__name__}); selling",
            position=str(pos.id),
        )
        exit_on_exchange(db, pos, ex, "stop_order_failed", now)
        return False
    if pos.market == "perp" and hasattr(ex, "place_take"):
        try:
            pos.take_order_id = ex.place_take(pos.symbol, fill.qty, pos.take)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - the stop protects; the bot then watches the target itself
            event(
                db,
                pos.owner_id,
                "warning",
                f"{pos.symbol}: target order refused ({type(exc).__name__}); the bot watches the target",
                position=str(pos.id),
            )
    actual = fill.qty * abs(fill.price - pos.stop)
    if pos.initial_risk and actual > pos.initial_risk * SLIPPAGE_WARN:
        event(
            db,
            pos.owner_id,
            "warning",
            f"{pos.symbol}: fill at {fill.price} raised the risk to {actual:.4f} (planned {pos.initial_risk:.4f})",
            position=str(pos.id),
        )
    return True


def reconcile(db: Session, bot: Bot, ex, account: PaperAccount, now: datetime) -> None:
    """Entries recorded but not confirmed (crash or timeout between order and booking): ask the exchange."""
    base = ex
    for pos in db.scalars(select(Position).where(Position.owner_id == bot.owner_id, Position.status == "opening")):
        ex = ex_for(pos, base)
        found = ex.find(pos.symbol, pos.client_order_id)
        if found == "pending":
            continue
        if found is None:
            if now - pos.opened_at > timedelta(minutes=2):
                event(
                    db,
                    bot.owner_id,
                    "rejected",
                    f"{pos.symbol}: entry order not found on the exchange, dropped",
                    position=str(pos.id),
                )
                db.delete(pos)
            continue
        if not complete_entry(db, pos, found, ex, account, now):
            continue
        event(
            db,
            bot.owner_id,
            "entry",
            f"{pos.symbol} entry confirmed later: {found.qty} at {found.price}",
            position=str(pos.id),
        )
        if bot.status == "STOPPED" and bot.status_reason in HALTED:
            exit_on_exchange(db, pos, ex, "emergency_exit", now)  # bought after an emergency stop: sell again


def client_order_id(owner_id: uuid.UUID, signal_id: uuid.UUID) -> str:
    """Same signal for the same account -> same id: a repeated tick can never open a second position."""
    return hashlib.sha256(f"{owner_id}:{signal_id}".encode()).hexdigest()[:32]


def not_selected(db: Session, bot: Bot, sig: TradingSignal) -> str | None:
    """Why the strategy selection keeps this bot from trading the signal (None = it may trade it)."""
    if bot.combos is not None and f"{sig.strategy_id}|{sig.symbol}" not in bot.combos:
        return "combination_not_selected"
    if bot.auto_manage:
        from vektor.modules.research.models import StrategyStage
        from vektor.modules.signals.service import market_state

        stage = db.get(StrategyStage, (sig.strategy_id, sig.symbol))
        if stage is not None and stage.allowed_states:
            state = market_state(db, sig.exchange, sig.symbol)
            if state not in stage.allowed_states:
                return "market_state_not_suitable"
    return None


RISK_BASE_STEP = D("0.05")  # a 5 % change of the capital moves the base for the trade size
RISK_BASE_EVERY = timedelta(days=7)


def step_risk_base(account: PaperAccount, eq: Decimal, now: datetime) -> bool:
    """Move the base for the trade size only weekly or after a 5 % change, not with every swing of the capital."""
    base = account.risk_base
    due = base is None or account.risk_base_at is None or now - account.risk_base_at >= RISK_BASE_EVERY
    if not due and base and abs(eq / base - 1) < RISK_BASE_STEP:
        return False
    account.risk_base, account.risk_base_at = eq, now
    return True


def account_state(db: Session, bot: Bot, account: PaperAccount, eq: Decimal) -> AccountState:
    sides = list(
        db.scalars(
            select(Position.side).where(Position.owner_id == bot.owner_id, Position.status.in_(("open", "opening")))
        )
    )
    return AccountState(
        open_long=sum(1 for s in sides if s != "short"),
        open_short=sum(1 for s in sides if s == "short"),
        equity=eq,
        available=account.cash,
        peak_equity=account.peak_equity,
        day_start_equity=account.day_start_equity,
        week_start_equity=account.week_start_equity or D(0),
        open_positions=len(open_positions(db, bot.owner_id)) + _opening(db, bot.owner_id),
        consecutive_losses=account.consecutive_losses,
        last_loss_at=account.last_loss_at,
        risk_equity=account.risk_base or D(0),
        open_risk_long=sum((p.initial_risk for p in open_positions(db, bot.owner_id) if p.side != "short"), D(0)),
        open_risk_short=sum((p.initial_risk for p in open_positions(db, bot.owner_id) if p.side == "short"), D(0)),
        open_symbols=frozenset(
            db.scalars(
                select(Position.symbol).where(
                    Position.owner_id == bot.owner_id, Position.status.in_(("open", "opening"))
                )
            )
        ),
    )


def test_trade(
    db: Session,
    bot: Bot,
    quote: Quote | None = None,
    now: datetime | None = None,
    market_kind: str = "spot",
    side: str = "long",
) -> Position:
    """A small trade the user starts by hand to check the whole chain without waiting for a market signal.

    It takes the same path as a strategy signal: Risk Manager (all limits and locks apply, risk 0.1 % of capital),
    exchange balance check, market buy, stop resting on the exchange, Telegram messages. The bot sells it after
    TEST_HOLD; the stop and the target stay active meanwhile.
    """
    now = now or datetime.now(UTC)
    if bot.mode not in MODES:
        raise AppError("live_not_available", 403)
    if open_positions(db, bot.owner_id) or _opening(db, bot.owner_id):
        raise AppError("close_positions_first", 409)
    _, account = get_or_create(db, bot.owner_id)
    symbol = bot.symbols[0]
    if side == "short":
        market_kind = "perp"  # a short exists only on futures
    try:
        q = (quote or live_quote)(symbol)
        ask = D(str(q["ask"] if side == "long" else q["bid"]))
    except Exception as exc:  # noqa: BLE001 - reported to the user
        raise AppError("no_market_data", 503) from exc
    sign = -1 if side == "short" else 1
    sig = TradingSignal(
        exchange=get_settings().exchange,
        symbol=symbol,
        strategy_id=TEST,
        strategy_version="1",
        timeframe="test",
        candle_time=now,
        direction=side,
        entry=ask,
        stop=ask * (1 - sign * TEST_STOP),
        take=ask * (1 + sign * TEST_TAKE),
        rr_after_costs=float(TEST_TAKE / TEST_STOP),
        regime="test",
        regime_confidence=0.0,
        checks=[],
    )
    sig.created_at = now
    db.add(sig)
    db.flush()
    settings = replace(risk_settings(bot), risk_per_trade=TEST_RISK)
    state = account_state(db, bot, account, equity(db, account, {}))
    event(db, bot.owner_id, "test", f"test trade requested on {symbol} ({market_kind} {side})", symbol=symbol)
    chosen = bot.market
    bot.market = market_kind  # this one trade only: _enter reads the market from the bot
    try:
        pos, reasons = _enter(db, bot, sig, settings, state, {symbol: q}, executor_for(db, bot), account, now)
    finally:
        bot.market = chosen
    if pos is None:
        raise AppError("test_trade_refused", 409, extra={"reasons": reasons})
    return pos


CORRELATION_DAYS = 30


def correlation(a: pd.Series, b: pd.Series, min_points: int = 200) -> float | None:
    """Correlation of hourly returns over the hours both series have. None when there are too few."""
    both = pd.concat([a.pct_change(), b.pct_change()], axis=1, join="inner").dropna()
    if len(both) < min_points:
        return None
    value = both.iloc[:, 0].corr(both.iloc[:, 1])
    return None if pd.isna(value) else float(value)


def max_correlation(db: Session, exchange: str, symbol: str, others: frozenset[str], now: datetime) -> Decimal | None:
    """The highest correlation of `symbol` with any of `others`; unknown pairs do not block a trade."""
    from vektor.modules.marketdata import service as market

    start = now - timedelta(days=CORRELATION_DAYS)
    closes = {s: market.candles_frame(db, exchange, s, "1h", start=start)["close"] for s in {symbol, *others}}
    found = [c for o in others if (c := correlation(closes[symbol], closes[o])) is not None]
    return D(str(round(max(found), 4))) if found else None


def _enter(
    db: Session,
    bot: Bot,
    sig: TradingSignal,
    settings: RiskSettings,
    state: AccountState,
    quotes: dict[str, dict],
    ex,
    account: PaperAccount,
    now: datetime,
) -> tuple[Position | None, list[str]]:
    """One signal -> Risk Manager -> fill. Returns the position (None if refused) and the reasons."""
    coid = client_order_id(bot.owner_id, sig.id)
    if db.scalar(select(Position.id).where(Position.client_order_id == coid)):
        return None, ["duplicate"]
    if now - sig.candle_time > SIGNAL_MAX_AGE:
        event(
            db,
            bot.owner_id,
            "rejected",
            f"{sig.symbol} {sig.strategy_id}: signal too old",
            signal=str(sig.id),
            reasons=["signal_too_old"],
        )
        return None, ["signal_too_old"]
    q = quotes.get(sig.symbol)
    inst_row = db.get(InstrumentRow, (sig.exchange, sig.symbol))
    if q is None or inst_row is None or not q.get("bid") or not q.get("ask"):
        event(
            db,
            bot.owner_id,
            "rejected",
            f"{sig.symbol} {sig.strategy_id}: no market data",
            signal=str(sig.id),
            reasons=["no_market_data"],
        )
        return None, ["no_market_data"]
    inst = Instrument(sig.symbol, inst_row.qty_step, inst_row.min_qty, inst_row.min_notional, inst_row.price_tick)
    mkt = Market(
        bid=D(str(q["bid"])),
        ask=D(str(q["ask"])),
        data_time=datetime.fromisoformat(q["time"]) if q.get("time") else now,
        quote_volume_24h=D(str(q.get("quote_volume") or 0)),
    )
    others = state.open_symbols - {sig.symbol}
    if others:
        state = replace(state, correlation=max_correlation(db, sig.exchange, sig.symbol, others, now))
    side = "short" if sig.direction == "short" else "long"
    market_kind = "perp" if side == "short" or bot.market == "perp" else "spot"
    if market_kind == "perp":
        settings = replace(settings, fee_rate=PERP_FEE)
    prop = Proposal(sig.symbol, sig.entry, sig.stop, sig.take, str(sig.id), side=side, market=market_kind)
    verdict = approve(prop, settings, state, inst, mkt, now)
    if not verdict.approved:
        event(
            db,
            bot.owner_id,
            "rejected",
            f"{sig.symbol} {sig.strategy_id}: {', '.join(verdict.reasons)}",
            signal=str(sig.id),
            reasons=verdict.reasons,
        )
        return None, verdict.reasons
    qty, entry = verdict.qty, verdict.entry
    fee = qty * entry * (PERP_FEE if market_kind == "perp" else FEE)
    if ex is None:
        account.cash -= (verdict.margin if market_kind == "perp" else qty * entry) + fee
    pos = Position(
        owner_id=bot.owner_id,
        mode=bot.mode,
        status="open" if ex is None else "opening",
        exchange=sig.exchange,
        symbol=sig.symbol,
        strategy_id=sig.strategy_id,
        strategy_version=sig.strategy_version,
        signal_id=sig.id,
        client_order_id=coid,
        qty=qty,
        entry_price=entry,
        entry_fee=fee if ex is None else D(0),
        stop=verdict.stop,
        take=verdict.take,
        initial_risk=verdict.risk_amount,
        opened_at=now,
        checked_until=now,
        regime=sig.regime,
        market=market_kind,
        side=side,
        leverage=verdict.leverage,
        margin=verdict.margin if market_kind == "perp" else None,
        liquidation=verdict.liquidation,
    )
    db.add(pos)
    db.flush()
    ex = ex_for(pos, ex)
    if ex is not None:
        needed = (verdict.margin if market_kind == "perp" else verdict.qty * verdict.entry) * D("1.01")
        try:
            enough = ex.free(sig.symbol.split("/")[1]) >= needed
        except Exception:  # noqa: BLE001 - balance unknown: do not buy blind
            enough = False
        if not enough:
            db.delete(pos)
            event(
                db,
                bot.owner_id,
                "rejected",
                f"{sig.symbol} {sig.strategy_id}: exchange balance too low",
                signal=str(sig.id),
                reasons=["exchange_balance"],
            )
            return None, ["exchange_balance"]
        db.commit()  # the intent is stored before the order leaves: a crash cannot hide a real position
        try:
            fill = ex.buy(sig.symbol, verdict.qty, coid)
        except Exception as exc:  # noqa: BLE001 - maybe filled despite the error: ask by client id
            try:
                found = ex.find(sig.symbol, coid)
            except Exception:  # noqa: BLE001 - unknown: reconcile() asks again on the next tick
                found = "pending"
            if found == "pending":
                event(
                    db,
                    bot.owner_id,
                    "error",
                    f"{sig.symbol} buy unconfirmed ({type(exc).__name__}); will check",
                    position=str(pos.id),
                )
                return None, ["buy_unconfirmed"]
            if found is None:
                # the exchange's history can lag: reconcile() drops the entry if it is still unknown later
                event(
                    db,
                    bot.owner_id,
                    "error",
                    f"{sig.symbol} buy failed: {type(exc).__name__}: {str(exc)[:120]}",
                    signal=str(sig.id),
                    position=str(pos.id),
                )
                return None, ["buy_failed"]
            fill = found
        if not complete_entry(db, pos, fill, ex, account, now):
            return None, ["stop_refused"]
        qty, entry = pos.qty, pos.entry_price
    state.open_positions += 1
    if side == "short":
        state.open_risk_short += verdict.risk_amount
    else:
        state.open_risk_long += verdict.risk_amount
    state.available = account.cash
    state.open_symbols = state.open_symbols | {sig.symbol}
    event(
        db,
        bot.owner_id,
        "entry",
        f"{sig.symbol} {'sold short' if side == 'short' else 'bought'} {qty} at {entry:.6f} "
        f"({sig.strategy_id}, {bot.mode}{f', futures {pos.leverage}x' if market_kind == 'perp' else ''})",
        position=str(pos.id),
        signal=str(sig.id),
        risk=str(verdict.risk_amount),
    )
    return pos, []


def unknown_positions(db: Session, bot: Bot, ex) -> set[str]:
    """Futures positions on the exchange without a position in the bot (opened by hand or lost): reported, and
    the bot opens nothing new on that coin until they are gone."""
    if ex is None or not hasattr(ex, "ex"):
        return set()
    from vektor.modules.execution.bybit_perp import perp

    try:
        rows = ex.ex.fetch_positions([perp(s) for s in bot.symbols])
    except Exception:  # noqa: BLE001 - unknown state: no entries is the careful answer only for real trouble
        return set()
    known = {
        (p.symbol, p.side)
        for p in db.scalars(
            select(Position).where(
                Position.owner_id == bot.owner_id, Position.market == "perp", Position.status.in_(("open", "opening"))
            )
        )
    }
    found = set()
    for r in rows:
        size = D(str(r.get("contracts") or 0))
        symbol = (r.get("symbol") or "").split(":")[0]
        if size > 0 and (symbol, r.get("side")) not in known:
            found.add(symbol)
            event(
                db,
                bot.owner_id,
                "error",
                f"{symbol}: {r.get('side')} position of {size} on the exchange that the bot does not know; "
                "no new trades on this coin until it is closed",
                symbol=symbol,
            )
    return found


def tick(db: Session, bot: Bot, quote: Quote = live_quote, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    _, account = get_or_create(db, bot.owner_id)
    settings = risk_settings(bot)
    ex = executor_for(db, bot)
    if ex is not None:
        reconcile(db, bot, ex, account, now)
    for pos in open_positions(db, bot.owner_id):
        manage(db, pos, now, ex_for(pos, ex))
        db.commit()  # each position's result is kept even if a later step fails

    prices: dict[str, Decimal] = {}
    quotes: dict[str, dict] = {}
    wanted = sorted(set(bot.symbols) | {p.symbol for p in open_positions(db, bot.owner_id)})
    for symbol in wanted:
        for attempt in (1, 2):  # one timeout is usually gone on the second try
            try:
                quotes[symbol] = quote(symbol)
                prices[symbol] = D(str(quotes[symbol]["last"]))
                _price_misses.pop((bot.id, symbol), None)
                break
            except Exception as exc:  # noqa: BLE001 - no fresh price: no new entries for this symbol
                if attempt == 2:
                    log.info("no price for %s: %s", symbol, type(exc).__name__)
    missing = [s for s in wanted if s not in prices]
    if missing:
        _missing_prices(db, bot, missing, all_gone=len(missing) == len(wanted), now=now)
    held = open_positions(db, bot.owner_id)
    if any(p.symbol not in prices for p in held):
        # without a price the equity would be guessed: no lock decisions and no new entries until prices are back
        bot.last_tick_at = now
        return
    eq = equity(db, account, prices)
    today = now.date().isoformat()
    if account.day != today:
        account.day, account.day_start_equity = today, eq
    iso = now.isocalendar()
    week = f"{iso.year}-W{iso.week:02d}"
    if account.week != week:
        account.week, account.week_start_equity = week, eq
    step_risk_base(account, eq, now)
    account.peak_equity = max(account.peak_equity, eq)
    floor = capital_floor(bot, account)
    if eq <= floor and (bot.status != "STOPPED" or held):
        # last line of defence: everything is closed and the bot waits for a human decision
        if bot.status_reason != "capital floor reached":  # first time: tell the user; later ticks retry quietly
            event(
                db,
                bot.owner_id,
                "risk",
                f"capital floor reached: equity {eq:.2f} <= {floor:.2f}",
                lock="capital_floor",
                equity=str(eq),
            )
            bot.status, bot.status_reason = "STOPPED", "capital floor reached"
            event(db, bot.owner_id, "status", "capital floor -> STOPPED", status="STOPPED")
        close_all(db, bot, now, quote)
        bot.last_tick_at = now
        return
    if bot.status not in ("RUNNING", "RISK_LOCKED"):
        bot.last_tick_at = now  # paused or stopped: open positions were managed above, no new entries
        return

    state = account_state(db, bot, account, eq)
    lock = lock_state(settings, state, now)
    if lock:
        if bot.status != "RISK_LOCKED":
            bot.status, bot.status_reason = "RISK_LOCKED", lock
            event(db, bot.owner_id, "risk", f"risk lock: {lock}", lock=lock, equity=str(eq))
        bot.last_tick_at = now
        return
    if bot.status == "RISK_LOCKED":
        bot.status, bot.status_reason = "RUNNING", None
        event(db, bot.owner_id, "risk", "risk lock lifted", equity=str(eq))

    since = max(bot.last_tick_at or now - timedelta(hours=2), now - timedelta(hours=2))
    signals = db.scalars(
        select(TradingSignal)
        .where(
            TradingSignal.created_at > since,
            TradingSignal.status == "open",
            TradingSignal.strategy_id.in_(bot.strategies),
            TradingSignal.symbol.in_(bot.symbols),
        )
        .order_by(TradingSignal.created_at)
    ).all()
    unknown = unknown_positions(db, bot, ex)
    if len(signals) > 1:
        # several signals at once compete for the free slots: the combination with the best tested result first
        from vektor.modules.research.manage import expected_r

        rank = {(s.strategy_id, s.symbol): expected_r(db, s.strategy_id, s.symbol) for s in signals}
        signals = sorted(signals, key=lambda s: -rank[(s.strategy_id, s.symbol)])  # stable: ties keep their order
    for sig in signals:
        blocked = "unknown_exchange_position" if sig.symbol in unknown else not_selected(db, bot, sig)
        if blocked:
            if not db.scalar(
                select(BotEvent.id).where(
                    BotEvent.owner_id == bot.owner_id, BotEvent.data["signal"].astext == str(sig.id)
                )
            ):
                event(
                    db,
                    bot.owner_id,
                    "rejected",
                    f"{sig.symbol} {sig.strategy_id}: {blocked}",
                    signal=str(sig.id),
                    reasons=[blocked],
                )
            continue
        _enter(db, bot, sig, settings, state, quotes, ex, account, now)
    bot.last_tick_at = now


def stats(db: Session, owner_id: uuid.UUID, quote: Quote | None = None) -> dict:
    """Dashboard numbers, all from stored positions and live prices — nothing invented."""
    bot, account = get_or_create(db, owner_id)
    closed = list(db.scalars(select(Position).where(Position.owner_id == owner_id, Position.status == "closed")))
    opened = open_positions(db, owner_id)
    prices = {}
    for p in opened:
        try:
            prices[p.symbol] = D(str((quote or live_quote)(p.symbol)["last"]))
        except Exception:  # noqa: BLE001
            prices[p.symbol] = p.entry_price
    eq = equity(db, account, prices)
    now = datetime.now(UTC)
    pnls = [p.pnl for p in closed]
    wins, losses = [x for x in pnls if x > 0], [x for x in pnls if x <= 0]

    def realized_since(delta):
        return sum((p.pnl for p in closed if p.closed_at >= now - delta), D(0))

    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    unrealized = sum((_sign(p) * (prices[p.symbol] - p.entry_price) * p.qty - p.entry_fee for p in opened), D(0))
    gross_loss = -sum(losses, D(0))
    return {
        "mode": bot.mode,
        "status": bot.status,
        "status_reason": bot.status_reason,
        "currency": account.currency,
        "initial_balance": str(account.initial_balance),
        "equity": str(eq),
        "cash": str(account.cash),
        "in_positions": str(eq - account.cash),
        "realized_pnl": str(sum(pnls, D(0))),
        "unrealized_pnl": str(unrealized),
        "return_pct": float((eq / account.initial_balance - 1) * 100),
        "pnl_today": str(realized_since(now - midnight)),  # calendar day (UTC), like the daily loss limit
        "pnl_week": str(realized_since(timedelta(days=7))),
        "pnl_month": str(realized_since(timedelta(days=30))),
        "drawdown_pct": float((account.peak_equity - eq) / account.peak_equity * 100) if account.peak_equity else 0.0,
        "trades": len(closed),
        "win_rate": len(wins) / len(closed) * 100 if closed else None,
        "profit_factor": float(sum(wins, D(0)) / gross_loss) if gross_loss > 0 else None,
        "avg_win": str(sum(wins, D(0)) / len(wins)) if wins else None,
        "avg_loss": str(sum(losses, D(0)) / len(losses)) if losses else None,
        "gross_profit": str(sum(wins, D(0))),
        "gross_loss": str(gross_loss),
        "last_tick_at": bot.last_tick_at.isoformat() if bot.last_tick_at else None,
        "risk": bot.risk,
    }


PRICE_NOTE_REPEAT = timedelta(minutes=30)


PRICE_MISS_TICKS = 3  # ticks in a row (about six minutes) before a single coin's missing price is reported
_price_misses: dict[tuple[uuid.UUID, str], int] = {}


def _missing_prices(db: Session, bot: Bot, missing: list[str], all_gone: bool, now: datetime) -> None:
    """One note per outage instead of one error per coin and tick.

    No price at all is the network (typically a computer just waking up): a warning. Only some coins missing
    points at the exchange or the coin: an error, which also reaches Telegram.
    """
    if not all_gone:
        # a coin missing once is a lost request; it is a fault of the coin or the exchange only when it lasts
        lasting = []
        for symbol in missing:
            n = _price_misses[(bot.id, symbol)] = _price_misses.get((bot.id, symbol), 0) + 1
            if n >= PRICE_MISS_TICKS:
                lasting.append(symbol)
        if not lasting:
            return
        missing = lasting
    kind = "warning" if all_gone else "error"
    message = "no live prices, network not reachable" if all_gone else f"no live price for {', '.join(missing)}"
    recent = db.scalar(
        select(BotEvent.id).where(
            BotEvent.owner_id == bot.owner_id,
            BotEvent.message == message,
            BotEvent.created_at > now - PRICE_NOTE_REPEAT,
        )
    )
    if recent is None:
        event(db, bot.owner_id, kind, message, symbols=missing)


NETWORK_GRACE = timedelta(minutes=20)
_network_since: dict[uuid.UUID, datetime] = {}


OUTAGE = "exchange outage"
# Bybit's own failures ("Internal System Error", server timeout): the request was fine, their side is down
_SERVER_FAULTS = ('"retCode":10016', '"retCode":10000', "Internal System Error")


def _passing(exc: Exception) -> bool:
    """Connection trouble, timeouts, rate limits, clock offsets and failures on the exchange's own side pass by
    themselves; everything else is a fault."""
    import ccxt

    if isinstance(exc, ccxt.NetworkError):
        return True
    return isinstance(exc, ccxt.ExchangeError) and any(mark in str(exc) for mark in _SERVER_FAULTS)


def _stopped_by_outage(bot: Bot) -> bool:
    """The bot stands in ERROR only because the exchange did not answer: it resumes when the exchange is back."""
    reason = bot.status_reason or ""
    return bot.status == "ERROR" and (reason.startswith(OUTAGE) or any(mark in reason for mark in _SERVER_FAULTS))


@queue.handler("bot.tick")
def tick_job(db: Session, job: Job) -> None:
    prices, prices_at = shared_quotes(live_quote), time.monotonic()
    for bot in db.scalars(select(Bot).where(Bot.mode.in_(MODES))):
        holding = db.scalar(
            select(Position.id)
            .where(Position.owner_id == bot.owner_id, Position.status.in_(("open", "opening")))
            .limit(1)
        )
        waiting = _stopped_by_outage(bot)
        if bot.status not in ("RUNNING", "RISK_LOCKED") and holding is None and not waiting:
            continue
        if time.monotonic() - prices_at > QUOTES_MAX_AGE:
            prices, prices_at = shared_quotes(live_quote), time.monotonic()
        try:
            tick(db, bot, prices)
            if waiting:
                bot.status, bot.status_reason = "RUNNING", None
                event(db, bot.owner_id, "status", "exchange is back -> RUNNING", status="RUNNING")
            db.commit()
            _network_since.pop(bot.id, None)
        except Exception as exc:  # noqa: BLE001 - one broken bot must not stop the others
            db.rollback()
            bot = db.get(Bot, bot.id)
            now = datetime.now(UTC)
            if _passing(exc):
                # the stops rest on the exchange, so a short outage is safe: try again on the next tick and only
                # stop the bot when the exchange stays unreachable
                since = _network_since.setdefault(bot.id, now)
                if since == now:
                    event(db, bot.owner_id, "warning", f"exchange not reachable, retrying: {type(exc).__name__}")
                    db.commit()
                if now - since < NETWORK_GRACE or waiting:
                    continue  # within the grace time, or already reported: no new message every tick
                _network_since.pop(bot.id, None)
                bot.status, bot.status_reason = "ERROR", f"{OUTAGE}: {type(exc).__name__}: {exc}"[:200]
                event(db, bot.owner_id, "error", f"bot error: {bot.status_reason}")
                db.commit()
                continue
            _network_since.pop(bot.id, None)
            bot.status, bot.status_reason = "ERROR", f"{type(exc).__name__}: {exc}"[:200]
            event(db, bot.owner_id, "error", f"bot error: {bot.status_reason}")
            db.commit()


def week_summary(db: Session, bot: Bot, now: datetime | None = None) -> dict:
    """The last seven days for the weekly report; check trades are left out."""
    from vektor.jobs import queue as jobs
    from vektor.modules.research.models import StrategyDecision

    now = now or datetime.now(UTC)
    since = now - timedelta(days=7)
    closed = [
        p
        for p in db.scalars(
            select(Position).where(
                Position.owner_id == bot.owner_id, Position.status == "closed", Position.closed_at >= since
            )
        )
        if p.strategy_id != "test"
    ]
    _, account = get_or_create(db, bot.owner_id)
    changes = [
        {"strategy": d.strategy_id, "symbol": d.symbol, "from": d.stage_from, "to": d.stage_to}
        for d in db.scalars(
            select(StrategyDecision).where(StrategyDecision.created_at >= since).order_by(StrategyDecision.created_at)
        )
    ]
    return {
        "pnl": sum((p.pnl or D(0) for p in closed), D(0)),
        "currency": account.currency,
        "trades": len(closed),
        "wins": sum(1 for p in closed if (p.pnl or 0) > 0),
        "sum_r": float(sum((p.pnl / p.initial_risk for p in closed if p.pnl is not None and p.initial_risk), D(0))),
        "uptime": jobs.uptime(db, days=7),
        "combos": len(bot.combos or []),
        "changes": changes,
    }


@queue.handler("notify.daily_report")
def daily_report_job(db: Session, job: Job) -> None:
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import closed_today, notify

    for bot in db.scalars(select(Bot)):
        s = stats(db, bot.owner_id)
        s["open_positions"] = len(open_positions(db, bot.owner_id))
        closed = closed_today(db, bot.owner_id)
        wins = sum(1 for p in closed if (p.pnl or 0) > 0)
        loc = texts.locale(db, bot.owner_id)
        notify(db, bot.owner_id, "report", texts.report(loc, s, bot, len(closed), wins, datetime.now(UTC)))
        if datetime.now(UTC).weekday() == 0:  # Monday: how healthy was the trading over the last 30 days
            from vektor.modules.bot import performance

            notify(db, bot.owner_id, "report", texts.weekly_msg(loc, week_summary(db, bot)))

            notify(
                db, bot.owner_id, "report", texts.performance_msg(loc, performance.report(db, bot.owner_id, days=30))
            )
