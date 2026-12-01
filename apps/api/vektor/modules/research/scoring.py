"""One way to judge every strategy: the same numbers, a Quality Score from 0 to 100 and a verdict.

Pure functions on lists of trade results, so every number can be checked by hand and tested without a database.
A good score is not a promise: it says how well the evidence so far holds together, not what the future pays.

Quality Score = sum of seven parts (weights in WEIGHTS):
- oos_profit_factor   profit factor on unseen data: 0 points at <= 0.8, full at >= 1.5
- consistency         the weaker of the in-sample and out-of-sample profit factors: 0 at <= 0.9, full at >= 1.3
- sample_size         out-of-sample trades: 0 at 0, full at >= 60
- significance        bootstrap probability that the average trade is above zero (all trades): 0 at 0.5, full at 0.95
- drawdown            out-of-sample max drawdown: full at <= 3 %, 0 at >= 15 %
- monte_carlo         share of reshuffled out-of-sample histories that end in profit: 0 at 0.5, full at 0.9
- stability           both halves of the out-of-sample period profitable = full, one = half, none = 0

Verdict (the bar was set before testing and is not moved to fit results):
- REJECT  loses money in-sample or out-of-sample, or has no out-of-sample trades
- WATCH   profitable in both periods but the evidence is thin (fewer than 30 out-of-sample trades,
          significance below 0.80 or score below 60)
- PASS    profitable in both periods, >= 30 out-of-sample trades, significance >= 0.80 and score >= 60
"""

import math
import random

WEIGHTS = {
    "oos_profit_factor": 25,
    "consistency": 15,
    "sample_size": 15,
    "significance": 15,
    "drawdown": 10,
    "monte_carlo": 10,
    "stability": 10,
}
MIN_OOS_TRADES = 30
MIN_SIGNIFICANCE = 0.80
PASS_SCORE = 60
STATUSES = ("PASS", "WATCH", "REJECT")


def _ramp(value: float | None, zero: float, full: float) -> float:
    """0..1, linear between `zero` and `full` (works in both directions)."""
    if value is None or math.isnan(value):
        return 0.0
    return max(0.0, min(1.0, (value - zero) / (full - zero)))


def profit_factor(pnls: list[float]) -> float | None:
    gain = sum(x for x in pnls if x > 0)
    loss = -sum(x for x in pnls if x <= 0)
    if loss > 0:
        return gain / loss
    return None if gain == 0 else float("inf")


def max_drawdown_pct(pnls: list[float], initial: float) -> float:
    """Largest fall from a peak of the account after each trade, in percent of that peak."""
    level = peak = initial
    worst = 0.0
    for x in pnls:
        level += x
        peak = max(peak, level)
        if peak > 0:
            worst = max(worst, (peak - level) / peak * 100)
    return worst


def trade_metrics(pnls: list[float], initial: float, years: float) -> dict:
    """The standard numbers for one period. `years` is the length of the period (for yearly figures)."""
    n = len(pnls)
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x <= 0]
    net = sum(pnls)
    dd = max_drawdown_pct(pnls, initial)
    mean = net / n if n else 0.0
    sd = math.sqrt(sum((x - mean) ** 2 for x in pnls) / (n - 1)) if n > 1 else 0.0
    down = [min(x, 0.0) for x in pnls]
    dsd = math.sqrt(sum(x * x for x in down) / n) if n else 0.0
    per_year = n / years if years > 0 else 0.0
    yearly_return_pct = net / initial * 100 / years if years > 0 else 0.0
    pf = profit_factor(pnls)
    return {
        "trades": n,
        "net_profit": net,
        "profit_factor": None if pf is None or math.isinf(pf) else pf,
        "win_rate": len(wins) / n * 100 if n else None,
        "expectancy": mean if n else None,  # average result of one trade, in account currency
        "avg_win": sum(wins) / len(wins) if wins else None,
        "avg_loss": sum(losses) / len(losses) if losses else None,
        "max_drawdown_pct": dd,
        # per-trade ratios scaled by trades per year; comparable between strategies, not with fund Sharpe ratios
        "sharpe": mean / sd * math.sqrt(per_year) if sd > 0 else None,
        "sortino": mean / dsd * math.sqrt(per_year) if dsd > 0 else None,
        "calmar": yearly_return_pct / dd if dd > 0 else None,
    }


def bootstrap_positive(pnls: list[float], rounds: int = 2000, seed: int = 7) -> float | None:
    """Share of resampled trade histories whose average trade is above zero (0..1). None below 5 trades."""
    n = len(pnls)
    if n < 5:
        return None
    rng = random.Random(seed)  # noqa: S311 - statistics, reproducible on purpose; not security
    hits = sum(1 for _ in range(rounds) if sum(rng.choices(pnls, k=n)) > 0)
    return hits / rounds


def monte_carlo(pnls: list[float], initial: float, rounds: int = 1000, seed: int = 11) -> dict | None:
    """Trade order and luck varied: resample the trades with replacement and look at the spread of outcomes."""
    n = len(pnls)
    if n < 5:
        return None
    rng = random.Random(seed)  # noqa: S311 - statistics, reproducible on purpose; not security
    nets, dds = [], []
    for _ in range(rounds):
        sample = rng.choices(pnls, k=n)
        nets.append(sum(sample))
        dds.append(max_drawdown_pct(sample, initial))
    nets.sort()
    dds.sort()
    return {
        "rounds": rounds,
        "profit_share": sum(1 for x in nets if x > 0) / rounds,
        "net_p5": nets[int(rounds * 0.05)],
        "net_median": nets[rounds // 2],
        "net_p95": nets[int(rounds * 0.95)],
        "drawdown_p95_pct": dds[int(rounds * 0.95)],
    }


def halves_positive(pnls: list[float]) -> int:
    """How many halves of the period (by trade count) ended in profit: 0, 1 or 2."""
    if len(pnls) < 4:
        return 0
    mid = len(pnls) // 2
    return int(sum(pnls[:mid]) > 0) + int(sum(pnls[mid:]) > 0)


def regime_filter(
    is_trades: list[tuple[str, float]], oos_trades: list[tuple[str, float]], min_trades: int = 10
) -> dict:
    """Would trading only in the market states that worked in-sample have helped on unseen data?

    Each trade is (market state at entry, result). The allowed states are chosen on the in-sample trades only
    (profit factor above 1 with at least `min_trades` trades); the out-of-sample trades in those states are the
    honest check. Removing trades after the fact ignores that a skipped trade could have freed the slot for
    another signal, so this is an estimate that has to be confirmed by a real run before it is used.
    """
    groups: dict[str, list[float]] = {}
    for state, pnl in is_trades:
        groups.setdefault(state, []).append(pnl)
    allowed = sorted(s for s, p in groups.items() if len(p) >= min_trades and (profit_factor(p) or 0) > 1)
    kept = [pnl for state, pnl in oos_trades if state in allowed]
    everything = [pnl for _, pnl in oos_trades]
    pf_all, pf_kept = profit_factor(everything), profit_factor(kept)
    return {
        "allowed": allowed,
        "oos_trades": len(kept),
        "oos_net": sum(kept),
        "oos_profit_factor": None if pf_kept is None or math.isinf(pf_kept) else pf_kept,
        "oos_net_unfiltered": sum(everything),
        "helps": bool(allowed)
        and len(kept) >= min_trades
        and sum(kept) > sum(everything)
        and (pf_kept or 0) > (pf_all or 0),
    }


def cost_stress(trades: list[tuple[float, float]], extra_per_side: float) -> dict:
    """The same trades with higher costs. Each trade is (turnover = entry value + exit value, pnl)."""
    pnls = [pnl - turnover * extra_per_side for turnover, pnl in trades]
    pf = profit_factor(pnls)
    net = sum(pnls)
    return {
        "extra_per_side": extra_per_side,
        "net_profit": net,
        "profit_factor": None if pf is None or math.isinf(pf) else pf,
        "survives": bool(pnls) and net > 0,
    }


def walk_forward(trades: list[tuple[float, float]], folds: int = 4) -> dict:
    """Result per equal stretch of time. Each trade is (position in the period 0..1, pnl)."""
    parts = [{"trades": 0, "net_profit": 0.0} for _ in range(folds)]
    for where, pnl in trades:
        part = parts[min(folds - 1, max(0, int(where * folds)))]
        part["trades"] += 1
        part["net_profit"] += pnl
    return {"folds": parts, "positive": sum(1 for p in parts if p["net_profit"] > 0), "of": folds}


def quality(is_pnls: list[float], oos_pnls: list[float], initial: float = 100.0) -> dict:
    """Score, its parts, the verdict and the reasons in plain codes (translated by the interface)."""
    pf_is, pf_oos = profit_factor(is_pnls), profit_factor(oos_pnls)
    significance = bootstrap_positive(is_pnls + oos_pnls)
    mc = monte_carlo(oos_pnls, initial)
    dd_oos = max_drawdown_pct(oos_pnls, initial)
    weakest = None if pf_is is None or pf_oos is None else min(pf_is, pf_oos)
    share = {
        "oos_profit_factor": _ramp(pf_oos, 0.8, 1.5),
        "consistency": _ramp(weakest, 0.9, 1.3),
        "sample_size": _ramp(len(oos_pnls), 0, 60),
        "significance": _ramp(significance, 0.5, 0.95),
        "drawdown": _ramp(dd_oos, 15.0, 3.0) if oos_pnls else 0.0,
        "monte_carlo": _ramp(mc["profit_share"] if mc else None, 0.5, 0.9),
        "stability": halves_positive(oos_pnls) / 2,
    }
    parts = {k: round(share[k] * w, 1) for k, w in WEIGHTS.items()}
    score = round(sum(parts.values()), 1)

    reasons = []
    if not oos_pnls:
        reasons.append("no_oos_trades")
    if pf_is is not None and pf_is <= 1:
        reasons.append("loses_in_sample")
    if pf_oos is not None and pf_oos <= 1:
        reasons.append("loses_out_of_sample")
    if not is_pnls:
        reasons.append("no_is_trades")
    if reasons:
        status = "REJECT"
    else:
        if len(oos_pnls) < MIN_OOS_TRADES:
            reasons.append("few_oos_trades")
        if significance is None or significance < MIN_SIGNIFICANCE:
            reasons.append("not_significant")
        if score < PASS_SCORE:
            reasons.append("score_below_pass")
        status = "WATCH" if reasons else "PASS"
    return {
        "score": score,
        "parts": parts,
        "status": status,
        "reasons": reasons,
        "significance": significance,
        "monte_carlo": mc,
    }
