"""Event-by-event backtest on 15-minute candles, using the same strategy and Risk Manager as live trading.

Bias protection:
- 1h and 4h candles are built from 15m candles and are only used once they are closed.
- A decision at the close of hour t is filled at the open of the next 15m candle (plus slippage).
- If stop and target are both touched inside one candle, the stop is assumed (conservative).
- Indicators are causal (tested: appending future data does not change past values).
"""

from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from decimal import Decimal as D

import numpy as np
import pandas as pd

from vektor.modules.analysis.indicators import add_all
from vektor.modules.risk.manager import AccountState, Instrument, Market, Proposal, RiskSettings, approve
from vektor.modules.strategy import registry

H1 = pd.Timedelta(hours=1)
H4 = pd.Timedelta(hours=4)
M15 = pd.Timedelta(minutes=15)


@dataclass
class Trade:
    entry_time: str
    exit_time: str
    entry: float
    exit: float
    qty: float
    fees: float
    pnl: float
    pnl_pct: float
    exit_reason: str
    stop: float
    take: float
    side: str = "long"
    funding: float = 0.0  # paid (+) or received (-) while a short was open


@dataclass
class Result:
    initial: float
    final: float
    trades: list[Trade] = field(default_factory=list)
    equity: list[tuple[str, float]] = field(default_factory=list)
    refused: dict[str, int] = field(default_factory=dict)
    signals: int = 0
    metrics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def resample(m15: pd.DataFrame, rule: str) -> pd.DataFrame:
    """OHLCV candles labelled by their open time; only complete candles are kept."""
    agg = m15.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    counts = m15["close"].resample(rule, label="left", closed="left").count()
    need = int(pd.Timedelta(rule) / M15)
    return agg[counts == need].dropna()


def validate(m15: pd.DataFrame) -> list[str]:
    """Data integrity problems that make a backtest untrustworthy."""
    problems = []
    if not m15.index.is_monotonic_increasing:
        problems.append("unsorted")
    if m15.index.has_duplicates:
        problems.append("duplicates")
    if ((m15["high"] < m15[["open", "close"]].max(axis=1)) | (m15["low"] > m15[["open", "close"]].min(axis=1))).any():
        problems.append("ohlc_inconsistent")
    if (m15[["open", "high", "low", "close"]] <= 0).any().any():
        problems.append("non_positive_price")
    gaps = m15.index.to_series().diff().dropna()
    if (gaps > M15).sum() > len(m15) * 0.01:
        problems.append("gaps")
    return problems


def metrics(result: Result) -> dict:
    pnls = np.array([t.pnl for t in result.trades])
    wins, losses = pnls[pnls > 0], pnls[pnls <= 0]
    eq = pd.Series([e for _, e in result.equity])
    rets = eq.pct_change().dropna()
    year = np.sqrt(24 * 365)
    downside = rets[rets < 0]
    peak = eq.cummax()
    dd = ((peak - eq) / peak).max() if len(eq) else 0.0
    gross_profit, gross_loss = float(wins.sum()), float(-losses.sum())
    in_market = sum((pd.Timestamp(t.exit_time) - pd.Timestamp(t.entry_time)) / H1 for t in result.trades)
    return {
        "net_profit": result.final - result.initial,
        "net_profit_pct": (result.final / result.initial - 1) * 100,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "trades": int(len(pnls)),
        "win_rate": float(len(wins) / len(pnls) * 100) if len(pnls) else None,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else None,
        "avg_trade": float(pnls.mean()) if len(pnls) else None,
        "avg_win": float(wins.mean()) if len(wins) else None,
        "avg_loss": float(losses.mean()) if len(losses) else None,
        "max_drawdown_pct": float(dd * 100),
        "sharpe": float(rets.mean() / rets.std() * year) if len(rets) > 1 and rets.std() > 0 else None,
        "sortino": float(rets.mean() / downside.std() * year) if len(downside) > 1 and downside.std() > 0 else None,
        "exposure_pct": float(in_market / max(len(eq), 1) * 100),
    }


@dataclass
class Prepared:
    """Indicator frames computed once and reused across runs (walk-forward, strategy comparison)."""

    m15: pd.DataFrame
    f15: pd.DataFrame
    h1: pd.DataFrame
    h4: pd.DataFrame
    quote_vol_24h: pd.Series


def prepare(m15: pd.DataFrame) -> Prepared:
    problems = validate(m15)
    if {"unsorted", "duplicates", "ohlc_inconsistent", "non_positive_price"} & set(problems):
        raise ValueError(f"bad market data: {problems}")
    return Prepared(
        m15=m15,
        f15=add_all(m15),
        h1=add_all(resample(m15, "1h")),
        h4=add_all(resample(m15, "4h")),
        quote_vol_24h=(m15["volume"] * m15["close"]).rolling(96).sum(),
    )


def mirror(m15: pd.DataFrame) -> pd.DataFrame:
    """The price turned upside down (k / price): a long on it is a short on the real market.

    A short strategy is the long strategy applied to this series; its levels are mapped back with k / level.
    """
    k = mirror_k(m15)
    out = m15.copy()
    out["open"], out["close"] = k / m15["open"], k / m15["close"]
    out["high"], out["low"] = k / m15["low"], k / m15["high"]
    return out


def mirror_k(m15: pd.DataFrame) -> float:
    return float(m15["close"].iloc[0]) ** 2


def _last_bar(f15: pd.DataFrame, end: pd.Timestamp | None) -> tuple[pd.Timestamp, float]:
    """Close time and price of the last 15m candle inside the tested period.

    A position still open there is closed at that price. Taking the end of all data instead would book the price
    of a much later day on a test that stops earlier (in-sample part, walk-forward windows).
    """
    upto = f15 if end is None else f15.loc[: end - M15]
    upto = upto if len(upto) else f15
    return upto.index[-1] + M15, float(upto["close"].iloc[-1])


def run(
    m15: pd.DataFrame | Prepared,
    params=None,
    risk: RiskSettings = RiskSettings(),
    instrument: Instrument | None = None,
    initial: float = 100.0,
    spread: float = 0.0002,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    strategy: str = "trend_momentum",
    side: str = "long",
    signal_prep: Prepared | None = None,
    funding: pd.Series | None = None,
    mirror_scale: float | None = None,
    market: str = "spot",
    max_leverage: int = 1,
    maker_entry: bool = False,
    maker_take: bool = False,
) -> Result:
    """m15: UTC DatetimeIndex (candle open time), columns open/high/low/close/volume (base volume)."""
    module = registry.get(strategy)
    params = params if params is not None else module.Params()
    prep = m15 if isinstance(m15, Prepared) else prepare(m15)
    if side == "short" or market == "perp":  # shorts exist only on futures
        params = replace(params, fee_rate=PERP_FEE)
        return _run_futures(
            prep,
            module,
            params,
            risk,
            instrument,
            initial,
            spread,
            start,
            end,
            side,
            signal_prep,
            funding,
            mirror_scale,
            max_leverage,
            maker_entry,
            maker_take,
        )
    m15, f15, h1, h4, quote_vol_24h = prep.m15, prep.f15, prep.h1, prep.h4, prep.quote_vol_24h
    instrument = instrument or Instrument("X", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    risk = RiskSettings(
        **{**asdict(risk), "fee_rate": D(str(params.fee_rate)), "slippage_rate": D(str(params.slippage_rate))}
    )
    max_hold = pd.Timedelta(hours=getattr(params, "max_hold_hours", 0) or 0)

    cash, qty, pos = initial, 0.0, None
    peak, day, day_start = initial, None, initial
    week, week_start = None, initial
    losses_in_row, last_loss = 0, None
    res = Result(initial=initial, final=initial)
    fee, slip = params.fee_rate, params.slippage_rate

    h1_close_times = h1.index + H1
    for i, close_time in enumerate(h1_close_times):
        if start is not None and close_time < start:
            continue
        if end is not None and close_time > end:
            break
        bars = f15.loc[close_time - H1 : close_time - M15]  # the four 15m candles of this hour
        # 1) manage an open position candle by candle inside this hour
        if pos is not None:
            for t, bar in bars.iterrows():
                if t < pos["since"]:
                    continue
                exit_price, reason = None, None
                if pos.get("exit_next"):
                    exit_price, reason = bar["open"] * (1 - slip), pos["exit_next"]
                elif bar["low"] <= pos["stop"]:
                    exit_price, reason = min(pos["stop"], bar["open"]) * (1 - slip), "stop_loss"
                elif bar["high"] >= pos["take"]:
                    exit_price, reason = max(pos["take"], bar["open"]), "take_profit"
                if exit_price is not None:
                    proceeds = qty * exit_price
                    exit_fee = proceeds * fee
                    cash += proceeds - exit_fee
                    pnl = proceeds - exit_fee - pos["cost"]
                    res.trades.append(
                        Trade(
                            str(pos["time"]),
                            str(t + M15),
                            pos["entry"],
                            exit_price,
                            qty,
                            pos["fee"] + exit_fee,
                            pnl,
                            pnl / pos["cost"] * 100,
                            reason,
                            pos["stop"],
                            pos["take"],
                        )
                    )
                    losses_in_row = losses_in_row + 1 if pnl <= 0 else 0
                    last_loss = (t + M15).to_pydatetime() if pnl <= 0 else last_loss
                    qty, pos = 0.0, None
                    break
        price = float(h1["close"].iloc[i])
        equity = cash + qty * price
        peak = max(peak, equity)
        if day != close_time.date():
            day, day_start = close_time.date(), equity
        if week != close_time.isocalendar()[:2]:
            week, week_start = close_time.isocalendar()[:2], equity
        res.equity.append((str(close_time), equity))

        # 2) strategy invalidation or time limit at the hour close -> sell at the next open
        h4_closed = h4.iloc[: h4.index.searchsorted(close_time - H4, side="right")]
        if pos is not None:
            reason = module.exit_signal(h4_closed, h1.iloc[: i + 1], params)
            if reason is None and max_hold and close_time - pos["time"] >= max_hold:
                reason = "time_exit"
            if reason:
                pos["exit_next"] = reason
            continue

        # 3) look for an entry with closed candles only
        m15_closed = f15.iloc[: f15.index.searchsorted(close_time - M15, side="right")]
        decision = module.evaluate(h4_closed, h1.iloc[: i + 1], m15_closed, params)
        if decision.action != "enter_long":
            continue
        res.signals += 1
        nxt = f15.iloc[f15.index.searchsorted(close_time) :]
        if nxt.empty:
            break
        ask = float(nxt["open"].iloc[0]) * (1 + spread / 2)
        acc = AccountState(
            equity=D(str(round(equity, 8))),
            available=D(str(round(cash, 8))),
            peak_equity=D(str(round(peak, 8))),
            day_start_equity=D(str(round(day_start, 8))),
            week_start_equity=D(str(round(week_start, 8))),
            consecutive_losses=losses_in_row,
            last_loss_at=last_loss,
        )
        qv = quote_vol_24h.loc[: close_time - M15]
        mkt = Market(
            bid=D(str(ask * (1 - spread))),
            ask=D(str(ask)),
            data_time=close_time.to_pydatetime(),
            quote_volume_24h=D(str(float(qv.iloc[-1]) if len(qv) and not np.isnan(qv.iloc[-1]) else 0)),
            abnormal_volatility=False,
        )
        prop = Proposal("X", D(str(decision.entry)), D(str(decision.stop)), D(str(decision.take)), str(close_time))
        verdict = approve(prop, risk, acc, instrument, mkt, close_time.to_pydatetime())
        if not verdict.approved:
            for r in verdict.reasons:
                res.refused[r] = res.refused.get(r, 0) + 1
            continue
        qty = float(verdict.qty)
        fill = float(verdict.entry)
        cost = qty * fill
        entry_fee = cost * fee
        cash -= cost + entry_fee
        pos = {
            "time": nxt.index[0],
            "since": nxt.index[0],
            "entry": fill,
            "stop": float(verdict.stop),
            "take": float(verdict.take),
            "cost": cost + entry_fee,
            "fee": entry_fee,
        }

    if pos is not None:  # close at the last price so the result is comparable
        last_t, last_p = _last_bar(f15, end)
        last_p *= 1 - slip
        proceeds = qty * last_p
        cash += proceeds - proceeds * fee
        pnl = proceeds - proceeds * fee - pos["cost"]
        res.trades.append(
            Trade(
                str(pos["time"]),
                str(last_t),
                pos["entry"],
                last_p,
                qty,
                pos["fee"] + proceeds * fee,
                pnl,
                pnl / pos["cost"] * 100,
                "end_of_test",
                pos["stop"],
                pos["take"],
            )
        )
    res.final = cash
    res.metrics = metrics(res)
    return res


def walk_forward(m15: pd.DataFrame, grid: list, train: timedelta, test: timedelta, min_trades: int = 5, **kw) -> dict:
    """Pick parameters on each training window (by profit factor); judge them only on the next test window."""
    prep = m15 if isinstance(m15, Prepared) else prepare(m15)
    m15 = prep.m15
    windows, start = [], m15.index[0] + pd.Timedelta(days=60)  # warm-up for EMA 200 on 4h
    oos_trades: list[Trade] = []
    while start + train + test <= m15.index[-1]:
        best, best_pf = None, -1.0
        for p in grid:
            r = run(prep, p, start=start, end=start + train, **kw)
            pf = r.metrics["profit_factor"] or 0.0
            if r.metrics["trades"] >= min_trades and pf > best_pf:
                best, best_pf = p, pf
        if best is not None:
            r = run(prep, best, start=start + train, end=start + train + test, **kw)
            oos_trades += r.trades
            windows.append(
                {
                    "train_start": str(start),
                    "test_start": str(start + train),
                    "params": asdict(best),
                    "train_pf": best_pf,
                    "test": r.metrics,
                }
            )
        start += test
    pnl = np.array([t.pnl for t in oos_trades])
    gp, gl = float(pnl[pnl > 0].sum()), float(-pnl[pnl <= 0].sum())
    return {
        "windows": windows,
        "oos_trades": len(pnl),
        "oos_net": float(pnl.sum()),
        "oos_profit_factor": gp / gl if gl else None,
    }


FUNDING_HOURS = (0, 8, 16)  # Bybit settles perpetual funding at these UTC hours


PERP_FEE = 0.00055  # Bybit USDT perpetual, taker
MAKER_FEE = 0.0002  # Bybit USDT perpetual, maker (a resting limit order)
MAKER_OFFSET = 0.0005  # the entry limit sits this far inside the last close, so it rests instead of crossing
MAKER_WAIT_BARS = 4  # 15m candles the entry limit waits; not filled by then = no trade


def _run_futures(
    prep,
    module,
    params,
    risk,
    instrument,
    initial,
    spread,
    start,
    end,
    side,
    signal_prep,
    funding,
    k,
    max_leverage,
    maker_entry=False,
    maker_take=False,
) -> Result:
    """USDT perpetual, isolated margin, either side.

    Long: the strategy on the real price. Short: the strategy on the mirrored price (signal_prep), its levels mapped
    back with k / level. Execution, stops, targets, fees, funding and liquidation always use the real price.
    Funding: at a positive rate longs pay and shorts receive.
    maker_entry: a limit just inside the last close waits MAKER_WAIT_BARS candles (maker fee, no slippage); a signal
    whose limit is never touched is no trade. maker_take: the target rests on the exchange as a limit (maker fee).
    """
    m15, f15, h1, quote_vol_24h = prep.m15, prep.f15, prep.h1, prep.quote_vol_24h
    short = side == "short"
    if short:
        k = k if k is not None else mirror_k(m15)
        sig = signal_prep if signal_prep is not None else prepare(mirror(m15))
    else:
        sig = prep
    sh1, sh4, sf15 = sig.h1, sig.h4, sig.f15
    instrument = instrument or Instrument("X", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    risk = RiskSettings(
        **{
            **asdict(risk),
            "fee_rate": D(str(params.fee_rate)),
            "slippage_rate": D(str(params.slippage_rate)),
            "max_leverage": max_leverage,
        }
    )
    max_hold = pd.Timedelta(hours=getattr(params, "max_hold_hours", 0) or 0)
    fee, slip = params.fee_rate, params.slippage_rate
    sign = -1.0 if short else 1.0  # profit per unit = sign * (exit - entry)
    cash, qty, pos = initial, 0.0, None
    peak, day, day_start, week, week_start = initial, None, initial, None, initial
    losses_in_row, last_loss = 0, None
    res = Result(initial=initial, final=initial)

    def rate_at(t: pd.Timestamp) -> float:
        if funding is None or funding.empty:
            return 0.0
        v = funding.get(t)
        return float(v) if v is not None and not pd.isna(v) else 0.0

    def close(t, exit_price, reason):
        nonlocal cash, qty, pos, losses_in_row, last_loss
        exit_fee = qty * exit_price * (MAKER_FEE if maker_take and reason == "take_profit" else fee)
        pnl = sign * qty * (exit_price - pos["entry"]) - pos["fee"] - exit_fee - pos["funding"]
        if reason == "liquidation":  # the exchange keeps the whole margin; nothing beyond it is lost
            pnl = -pos["margin"] - pos["fee"]
        cash += pos["margin"] + pnl + pos["fee"]  # margin back, the entry fee was already paid
        res.trades.append(
            Trade(
                str(pos["time"]),
                str(t),
                pos["entry"],
                exit_price,
                qty,
                pos["fee"] + exit_fee,
                pnl,
                pnl / pos["margin"] * 100,
                reason,
                pos["stop"],
                pos["take"],
                side,
                pos["funding"],
            )
        )
        losses_in_row = losses_in_row + 1 if pnl <= 0 else 0
        last_loss = t.to_pydatetime() if pnl <= 0 else last_loss
        qty, pos = 0.0, None

    for i, close_time in enumerate(h1.index + H1):
        if start is not None and close_time < start:
            continue
        if end is not None and close_time > end:
            break
        bars = f15.loc[close_time - H1 : close_time - M15]
        if pos is not None:
            for t, bar in bars.iterrows():
                if t < pos["since"]:
                    continue
                if t.minute == 0 and t.hour in FUNDING_HOURS and t > pos["time"]:
                    pos["funding"] += sign * rate_at(t) * qty * float(bar["open"])
                o, hi, lo = bar["open"], bar["high"], bar["low"]
                against = hi if short else lo
                gap_beyond_liq = o >= pos["liq"] if short else o <= pos["liq"]
                hit_stop = against >= pos["stop"] if short else against <= pos["stop"]
                hit_take = lo <= pos["take"] if short else hi >= pos["take"]
                if gap_beyond_liq:  # opened beyond the liquidation price: the stop could not help
                    close(t + M15, pos["liq"], "liquidation")
                elif pos.get("exit_next"):
                    close(t + M15, o * (1 + sign * -slip), pos["exit_next"])
                elif hit_stop:
                    worst = max(pos["stop"], o) if short else min(pos["stop"], o)
                    close(t + M15, worst * (1 - sign * slip), "stop_loss")
                elif hit_take:
                    close(t + M15, min(pos["take"], o) if short else max(pos["take"], o), "take_profit")
                if pos is None:
                    break
        price = float(h1["close"].iloc[i])
        unreal = sign * qty * (price - pos["entry"]) if pos is not None else 0.0
        equity = cash + (pos["margin"] + unreal if pos is not None else 0.0)
        peak = max(peak, equity)
        if day != close_time.date():
            day, day_start = close_time.date(), equity
        if week != close_time.isocalendar()[:2]:
            week, week_start = close_time.isocalendar()[:2], equity
        res.equity.append((str(close_time), equity))

        sh4_closed = sh4.iloc[: sh4.index.searchsorted(close_time - H4, side="right")]
        if pos is not None:
            reason = module.exit_signal(sh4_closed, sh1.iloc[: i + 1], params)
            if reason is None and max_hold and close_time - pos["time"] >= max_hold:
                reason = "time_exit"
            if reason:
                pos["exit_next"] = reason
            continue

        sm15_closed = sf15.iloc[: sf15.index.searchsorted(close_time - M15, side="right")]
        decision = module.evaluate(sh4_closed, sh1.iloc[: i + 1], sm15_closed, params)
        if decision.action != "enter_long":
            continue
        res.signals += 1
        nxt = f15.iloc[f15.index.searchsorted(close_time) :]
        if nxt.empty:
            break
        mid = float(nxt["open"].iloc[0])
        acc = AccountState(
            equity=D(str(round(equity, 8))),
            available=D(str(round(cash, 8))),
            peak_equity=D(str(round(peak, 8))),
            day_start_equity=D(str(round(day_start, 8))),
            week_start_equity=D(str(round(week_start, 8))),
            consecutive_losses=losses_in_row,
            last_loss_at=last_loss,
        )
        qv = quote_vol_24h.loc[: close_time - M15]
        mkt = Market(
            bid=D(str(mid * (1 - spread / 2))),
            ask=D(str(mid * (1 + spread / 2))),
            data_time=close_time.to_pydatetime(),
            quote_volume_24h=D(str(float(qv.iloc[-1]) if len(qv) and not np.isnan(qv.iloc[-1]) else 0)),
        )
        levels = (decision.entry, decision.stop, decision.take)
        if short:  # levels of the mirrored long, back on the real price (stop above, target below)
            levels = tuple(k / v for v in levels)
        prop = Proposal("X", *(D(str(v)) for v in levels), str(close_time), side=side, market="perp")
        verdict = approve(prop, risk, acc, instrument, mkt, close_time.to_pydatetime())
        if not verdict.approved:
            for r in verdict.reasons:
                res.refused[r] = res.refused.get(r, 0) + 1
            continue
        qty = float(verdict.qty)
        fill = float(verdict.entry)
        margin = float(verdict.margin)
        entry_fee = qty * fill * fee
        opened = nxt.index[0]
        if maker_entry:
            limit = price * (1 - sign * MAKER_OFFSET)
            window = nxt.iloc[:MAKER_WAIT_BARS]
            touched = window[window["low"] <= limit] if not short else window[window["high"] >= limit]
            if touched.empty:
                res.refused["maker_not_filled"] = res.refused.get("maker_not_filled", 0) + 1
                qty = 0.0
                continue
            opened, fill = touched.index[0], limit
            entry_fee = qty * fill * MAKER_FEE
        cash -= margin + entry_fee
        pos = {
            "time": opened,
            "since": opened,
            "entry": fill,
            "stop": float(verdict.stop),
            "take": float(verdict.take),
            "margin": margin,
            "fee": entry_fee,
            "funding": 0.0,
            "liq": float(verdict.liquidation),
            "leverage": verdict.leverage,
        }

    if pos is not None:
        last_t, last_p = _last_bar(f15, end)
        close(last_t, last_p * (1 - sign * slip), "end_of_test")
    res.final = cash
    res.metrics = metrics(res)
    return res
