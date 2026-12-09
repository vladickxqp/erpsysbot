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
    max_per_side: int = 3  # open positions in one direction (long or short); 1 = at most one long and one short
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
    # all open risk in one direction together; correlated coins tend to hit their stops at the same time
    max_portfolio_heat: Decimal = D("0.015")
    # futures: the owner's ceiling; the trade uses the highest leverage at which the liquidation price stays
    # at least liquidation_safety times as far away as the stop. Leverage never changes the risk of a trade.
    max_leverage: int = 1
    maintenance_margin: Decimal = D("0.005")
    liquidation_safety: Decimal = D("2")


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
    open_risk_long: Decimal = D(0)  # sum of the planned risk of open long positions
    risk_equity: Decimal = D(0)  # capital the trade size is computed from (stepped); 0 = the current equity
    open_risk_short: Decimal = D(0)
    open_long: int = 0  # open or opening positions per direction
    open_short: int = 0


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
    market: str = "spot"  # spot | perp (USDT perpetual future; shorts are always perp)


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
    leverage: int = 1
    margin: Decimal = D(0)  # own money locked for the position (= notional on spot)
    liquidation: Decimal | None = None  # futures only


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
    elif (a.open_short if p.side == "short" else a.open_long) >= s.max_per_side:
        reasons.append("side_taken")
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

    if short or p.market == "perp":
        return _approve_perp(p, s, a, inst, m)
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
    sized_on = a.risk_equity or a.equity
    risk_amount = min(sized_on * s.risk_per_trade, a.equity * s.max_portfolio_heat - a.open_risk_long)
    if risk_amount <= 0:
        return RiskDecision(False, ["portfolio_heat"])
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


def safe_leverage(stop_distance: Decimal, s: RiskSettings) -> int:
    """Highest whole leverage <= the owner's ceiling whose liquidation is safely beyond the stop.

    Isolated margin: liquidation sits about (1 / leverage - maintenance margin) away from the entry.
    """
    if stop_distance <= 0:
        return 1
    limit = 1 / (s.liquidation_safety * stop_distance + s.maintenance_margin)
    return max(1, min(int(s.max_leverage), int(limit)))


def liquidation_price(entry: Decimal, leverage: int, side: str, s: RiskSettings) -> Decimal:
    gap = D(1) / D(leverage) - s.maintenance_margin
    return entry * (1 - gap) if side == "long" else entry * (1 + gap)


def _approve_perp(p: Proposal, s: RiskSettings, a: AccountState, inst: Instrument, m: Market) -> RiskDecision:
    """USDT perpetual, either side. Same risk budget and limits as spot; leverage only reduces the margin."""
    short = p.side == "short"
    if short:  # sell at the bid, stop above (rounded down = closer), target below (rounded up)
        stop, take = floor_step(p.stop, inst.price_tick), ceil_step(p.take, inst.price_tick)
        fill = m.bid * (1 - s.slippage_rate)
        if stop <= fill:
            return RiskDecision(False, ["stop_below_fill"])
        if take >= fill:
            return RiskDecision(False, ["target_already_reached"])
        move_risk, move_reward = stop - fill, fill - take
    else:  # buy at the ask, stop below (rounded up = closer), target above (rounded down)
        stop, take = ceil_step(p.stop, inst.price_tick), floor_step(p.take, inst.price_tick)
        fill = m.ask * (1 + s.slippage_rate)
        if stop >= fill:
            return RiskDecision(False, ["stop_above_fill"])
        if take <= fill:
            return RiskDecision(False, ["target_already_reached"])
        move_risk, move_reward = fill - stop, take - fill
    per_unit_risk = move_risk + fill * s.fee_rate + stop * (s.fee_rate + s.slippage_rate)
    per_unit_reward = move_reward - take * (s.fee_rate + s.slippage_rate) - fill * s.fee_rate
    if per_unit_reward / per_unit_risk < s.min_reward_risk:
        return RiskDecision(False, ["reward_too_small"])
    leverage = safe_leverage(move_risk / fill, s)
    open_same = a.open_risk_short if short else a.open_risk_long
    sized_on = a.risk_equity or a.equity
    risk_amount = min(sized_on * s.risk_per_trade, a.equity * s.max_portfolio_heat - open_same)
    if risk_amount <= 0:
        return RiskDecision(False, ["portfolio_heat"])
    if a.day_start_equity > 0:
        risk_amount = min(
            risk_amount, a.day_start_equity * s.daily_loss_limit - max(a.day_start_equity - a.equity, D(0))
        )
    if a.week_start_equity > 0:
        risk_amount = min(
            risk_amount, a.week_start_equity * s.weekly_loss_limit - max(a.week_start_equity - a.equity, D(0))
        )
    if risk_amount <= 0:
        return RiskDecision(False, ["daily_budget_used"])
    usable = min(a.available - a.equity * s.reserve, a.equity * s.max_position_exposure)
    if usable <= 0:
        return RiskDecision(False, ["insufficient_balance"])
    # the margin (notional / leverage) and the fees must fit into the usable money
    qty = min(risk_amount / per_unit_risk, usable / (fill * (D(1) / leverage + s.fee_rate)))
    qty = floor_step(qty, inst.qty_step)
    notional = qty * fill
    if qty < inst.min_qty or notional < inst.min_notional:
        return RiskDecision(False, ["below_min_order"], qty=qty, notional=notional)
    return RiskDecision(
        True,
        [],
        qty=qty,
        entry=fill,
        stop=stop,
        take=take,
        risk_amount=qty * per_unit_risk,
        notional=notional,
        leverage=leverage,
        margin=notional / leverage,
        liquidation=liquidation_price(fill, leverage, p.side, s),
    )
