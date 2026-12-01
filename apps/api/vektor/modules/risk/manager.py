"""Risk Manager: the only component allowed to turn a proposal into an order size.

Deterministic, pure and independent of strategy and AI: it can refuse any trade. All money values are Decimal.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_UP, Decimal

D = Decimal


@dataclass(frozen=True)
class RiskSettings:
    risk_per_trade: Decimal = D("0.005")  # 0.5 % of equity
    max_open_positions: int = 1
    daily_loss_limit: Decimal = D("0.015")  # 1.5 % of the day's starting equity
    weekly_loss_limit: Decimal = D("0.04")  # 4 % of the equity at the start of the ISO week
    max_drawdown: Decimal = D("0.10")  # from peak equity
    reserve: Decimal = D("0.30")  # never committed
    max_position_exposure: Decimal = D("0.70")  # of equity in one position
    max_consecutive_losses: int = 3
    cooldown: timedelta = timedelta(hours=24)
    max_spread: Decimal = D("0.002")
    max_data_age: timedelta = timedelta(minutes=90)
    min_quote_volume_24h: Decimal = D("1000000")
    fee_rate: Decimal = D("0.001")
    slippage_rate: Decimal = D("0.0005")
    min_reward_risk: Decimal = D("1.2")  # at the live fill price, after costs
    # a second position that moves almost like an open one doubles the same bet
    max_correlation: Decimal = D("0.8")


@dataclass
class AccountState:
    equity: Decimal  # cash + open positions at market
    available: Decimal  # free quote balance
    peak_equity: Decimal
    day_start_equity: Decimal
    open_positions: int = 0
    consecutive_losses: int = 0
    last_loss_at: datetime | None = None
    exchange_ok: bool = True
    open_symbols: frozenset[str] = frozenset()
    manual_lock: bool = False
    week_start_equity: Decimal = D(0)  # 0 = unknown: the weekly limit is not applied
    # highest correlation of the candidate with an open position (hourly returns, 30 days); None = nothing open
    correlation: Decimal | None = None


@dataclass(frozen=True)
class Instrument:
    symbol: str
    qty_step: Decimal
    min_qty: Decimal
    min_notional: Decimal
    price_tick: Decimal


@dataclass(frozen=True)
class Market:
    bid: Decimal
    ask: Decimal
    data_time: datetime
    quote_volume_24h: Decimal
    abnormal_volatility: bool = False


@dataclass
class Proposal:
    symbol: str
    entry: Decimal  # reference price from the strategy
    stop: Decimal
    take: Decimal
    signal_id: str
    side: str = "long"  # short: stop above the entry, target below


@dataclass
class RiskDecision:
    approved: bool
    reasons: list[str] = field(default_factory=list)
    lock: str | None = None  # daily_loss | weekly_loss | drawdown | cooldown | manual
    qty: Decimal = D(0)
    entry: Decimal = D(0)
    stop: Decimal = D(0)
    take: Decimal = D(0)
    risk_amount: Decimal = D(0)
    notional: Decimal = D(0)


def floor_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return value
    return (value / step).to_integral_value(rounding=ROUND_DOWN) * step


def ceil_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return value
    return (value / step).to_integral_value(rounding=ROUND_UP) * step


def lock_state(s: RiskSettings, a: AccountState, now: datetime) -> str | None:
    """A lock stops all new positions. Checked before anything else."""
    if a.manual_lock:
        return "manual"
    if a.peak_equity > 0 and (a.peak_equity - a.equity) / a.peak_equity >= s.max_drawdown:
        return "drawdown"
    if a.day_start_equity > 0 and (a.day_start_equity - a.equity) / a.day_start_equity >= s.daily_loss_limit:
        return "daily_loss"
    if a.week_start_equity > 0 and (a.week_start_equity - a.equity) / a.week_start_equity >= s.weekly_loss_limit:
        return "weekly_loss"
    if (
        a.consecutive_losses >= s.max_consecutive_losses
        and a.last_loss_at is not None
        and now - a.last_loss_at < s.cooldown
    ):
        return "cooldown"
    return None


def approve(p: Proposal, s: RiskSettings, a: AccountState, inst: Instrument, m: Market, now: datetime) -> RiskDecision:
    reasons: list[str] = []
    lock = lock_state(s, a, now)
    if lock:
        return RiskDecision(False, [f"locked:{lock}"], lock=lock)
    if not a.exchange_ok:
        reasons.append("exchange_unavailable")
    if a.open_positions >= s.max_open_positions:
        reasons.append("max_open_positions")
    if p.symbol in a.open_symbols:
        reasons.append("duplicate_position")
    elif a.correlation is not None and a.correlation > s.max_correlation:
        reasons.append("correlated_position")
    if now - m.data_time > s.max_data_age:
        reasons.append("stale_data")
    if m.bid <= 0 or m.ask <= 0 or m.ask < m.bid:
        reasons.append("invalid_quote")
    elif (m.ask - m.bid) / m.ask > s.max_spread:
        reasons.append("spread_too_wide")
    if m.quote_volume_24h < s.min_quote_volume_24h:
        reasons.append("low_liquidity")
    if m.abnormal_volatility:
        reasons.append("abnormal_volatility")
    short = p.side == "short"
    if not (p.take < p.entry < p.stop if short else p.stop < p.entry < p.take):
        reasons.append("invalid_levels")
    if reasons:
        return RiskDecision(False, reasons)

    if short:
        return _approve_short(p, s, a, inst, m)
    # Levels on the price grid: stop rounded up (closer, less risk), target rounded down.
    stop = ceil_step(p.stop, inst.price_tick)
    take = floor_step(p.take, inst.price_tick)
    # Expected fill: buy at the ask plus slippage. Risk per unit includes costs on both sides.
    fill = m.ask * (1 + s.slippage_rate)
    per_unit_risk = (fill - stop) + fill * s.fee_rate + stop * (s.fee_rate + s.slippage_rate)
    if per_unit_risk <= 0 or stop >= fill:
        return RiskDecision(False, ["stop_above_fill"])
    # The signal may be up to 90 minutes old: the target has to be worth it from today's price.
    if take <= fill:
        return RiskDecision(False, ["target_already_reached"])
    per_unit_reward = (take - fill) - take * (s.fee_rate + s.slippage_rate) - fill * s.fee_rate
    if per_unit_reward / per_unit_risk < s.min_reward_risk:
        return RiskDecision(False, ["reward_too_small"])
    risk_amount = a.equity * s.risk_per_trade
    if a.day_start_equity > 0:  # never risk more than what is left of today's loss limit
        day_left = a.day_start_equity * s.daily_loss_limit - max(a.day_start_equity - a.equity, D(0))
        risk_amount = min(risk_amount, day_left)
    if a.week_start_equity > 0:  # the same for the week
        week_left = a.week_start_equity * s.weekly_loss_limit - max(a.week_start_equity - a.equity, D(0))
        risk_amount = min(risk_amount, week_left)
    if risk_amount <= 0:
        return RiskDecision(False, ["daily_budget_used"])
    qty = risk_amount / per_unit_risk
    usable = min(a.available - a.equity * s.reserve, a.equity * s.max_position_exposure)
    if usable <= 0:
        return RiskDecision(False, ["insufficient_balance"])
    qty = min(qty, usable / (fill * (1 + s.fee_rate)))
    qty = floor_step(qty, inst.qty_step)
    notional = qty * fill
    if qty < inst.min_qty or notional < inst.min_notional:
        return RiskDecision(False, ["below_min_order"], qty=qty, notional=notional)
    actual_risk = qty * per_unit_risk
    return RiskDecision(
        True,
        [],
        qty=qty,
        entry=fill,
        stop=stop,
        take=take,
        risk_amount=actual_risk,
        notional=notional,
    )


def _size(
    s: RiskSettings, a: AccountState, inst: Instrument, fill: Decimal, per_unit_risk: Decimal
) -> RiskDecision | Decimal:
    """Quantity from the risk budget, capped by free money; or the refusal."""
    risk_amount = a.equity * s.risk_per_trade
    if a.day_start_equity > 0:
        day_left = a.day_start_equity * s.daily_loss_limit - max(a.day_start_equity - a.equity, D(0))
        risk_amount = min(risk_amount, day_left)
    if a.week_start_equity > 0:
        week_left = a.week_start_equity * s.weekly_loss_limit - max(a.week_start_equity - a.equity, D(0))
        risk_amount = min(risk_amount, week_left)
    if risk_amount <= 0:
        return RiskDecision(False, ["daily_budget_used"])
    qty = risk_amount / per_unit_risk
    usable = min(a.available - a.equity * s.reserve, a.equity * s.max_position_exposure)
    if usable <= 0:
        return RiskDecision(False, ["insufficient_balance"])
    # leverage 1: the whole notional is backed by own money, exactly like a spot purchase
    qty = min(qty, usable / (fill * (1 + s.fee_rate)))
    return floor_step(qty, inst.qty_step)


def _approve_short(p: Proposal, s: RiskSettings, a: AccountState, inst: Instrument, m: Market) -> RiskDecision:
    """Mirror of the long rules: sell at the bid, stop above (rounded down = closer), target below (rounded up)."""
    stop = floor_step(p.stop, inst.price_tick)
    take = ceil_step(p.take, inst.price_tick)
    fill = m.bid * (1 - s.slippage_rate)
    per_unit_risk = (stop - fill) + fill * s.fee_rate + stop * (s.fee_rate + s.slippage_rate)
    if per_unit_risk <= 0 or stop <= fill:
        return RiskDecision(False, ["stop_below_fill"])
    if take >= fill:
        return RiskDecision(False, ["target_already_reached"])
    per_unit_reward = (fill - take) - take * (s.fee_rate + s.slippage_rate) - fill * s.fee_rate
    if per_unit_reward / per_unit_risk < s.min_reward_risk:
        return RiskDecision(False, ["reward_too_small"])
    sized = _size(s, a, inst, fill, per_unit_risk)
    if isinstance(sized, RiskDecision):
        return sized
    qty = sized
    notional = qty * fill
    if qty < inst.min_qty or notional < inst.min_notional:
        return RiskDecision(False, ["below_min_order"], qty=qty, notional=notional)
    return RiskDecision(
        True, [], qty=qty, entry=fill, stop=stop, take=take, risk_amount=qty * per_unit_risk, notional=notional
    )
