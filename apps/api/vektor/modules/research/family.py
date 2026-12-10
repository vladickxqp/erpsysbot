"""A strategy judged on all coins at once, against the luck of picking winners.

Every week several hundred (strategy, coin, side) combinations are tested and the best are kept. Among so many,
some look good by chance, and the "unseen" part of the history is no longer unseen once it is used to choose.
The remedy is to ask the question once per strategy instead of once per combination: do its rules earn on ALL
coins together? A strategy with a real edge shows it across the market; a lucky combination stands alone.

A family (strategy and side) is robust when, summed over every coin of the universe,
- the in-sample result is positive, and
- the out-of-sample result stays positive with slippage doubled (the same robustness rule as for one combination).
Only combinations of robust families go straight to Demo; a PASS in another family is forward-tested in Paper.

Significance: the share of resampled histories (whole calendar weeks drawn with replacement, because trades of
different coins in the same week rise and fall together) in which the pooled out-of-sample result is positive.
It is information for the owner and part of what real money would need; it is not required for Demo.
"""

import random
from collections import defaultdict

from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.modules.research.models import StrategyEvaluation

WEEK = 7 * 86400
MIN_WEEKS = 20


def weekly_significance(trades: list[tuple[int, float]], rounds: int = 2000, seed: int = 7) -> float | None:
    """trades: (exit time in epoch seconds, result). None when the history is too short to say anything."""
    if not trades:
        return None
    by_week: dict[int, float] = defaultdict(float)
    for ts, pnl in trades:
        by_week[int(ts) // WEEK] += pnl
    first, last = min(by_week), max(by_week)
    weeks = [by_week.get(w, 0.0) for w in range(first, last + 1)]  # quiet weeks count: they are part of the record
    if len(weeks) < MIN_WEEKS:
        return None
    rng = random.Random(seed)  # noqa: S311 - statistics, reproducible on purpose; not security
    n = len(weeks)
    hits = sum(1 for _ in range(rounds) if sum(rng.choices(weeks, k=n)) > 0)
    return hits / rounds


def _num(d: dict | None, *path: str) -> float:
    for key in path:
        d = (d or {}).get(key)
    return float(d) if isinstance(d, int | float) else 0.0


def stats(evaluations: list[StrategyEvaluation]) -> dict:
    """Pooled numbers of one family from the newest evaluation of each coin."""
    coins = len(evaluations)
    oos = [_num(e.detail, "out_of_sample", "net_profit") for e in evaluations]
    ins = [_num(e.detail, "in_sample", "net_profit") for e in evaluations]
    stress = sum(_num(e.detail, "stress", "slippage_x2", "net_profit") for e in evaluations)
    gains = losses = 0.0
    pooled, complete = [], True
    for e in evaluations:
        o = (e.detail or {}).get("out_of_sample") or {}
        n, win_rate = o.get("trades") or 0, o.get("win_rate") or 0.0
        wins = n * win_rate / 100
        gains += wins * (o.get("avg_win") or 0.0)
        losses += (n - wins) * abs(o.get("avg_loss") or 0.0)
        rows = ((e.detail or {}).get("trades") or {}).get("out_of_sample")
        if rows is None:
            complete = complete and not n  # an evaluation from before trades were kept
        else:
            pooled += [(int(ts), float(pnl)) for ts, pnl in rows]
    return {
        "coins": coins,
        "coins_oos_positive": sum(v > 0 for v in oos),
        "coins_both_positive": sum(a > 0 and b > 0 for a, b in zip(ins, oos, strict=True)),
        "oos_trades": int(sum(_num(e.detail, "out_of_sample", "trades") for e in evaluations)),
        "in_sample_net": round(sum(ins), 2),
        "oos_net": round(sum(oos), 2),
        "oos_net_slippage_x2": round(stress, 2),
        "oos_profit_factor": round(gains / losses, 2) if losses > 0 else None,
        "significance": weekly_significance(pooled) if complete else None,
        "robust": sum(ins) > 0 and stress > 0,
        "passes": sum(e.status == "PASS" for e in evaluations),
    }


def families(db: Session, rows: list[StrategyEvaluation] | None = None) -> dict[str, dict]:
    """Every strategy side over the coins of the current universe."""
    from vektor.modules.research.service import latest

    universe = set(get_settings().symbols)
    groups: dict[str, list[StrategyEvaluation]] = defaultdict(list)
    for e in rows if rows is not None else latest(db):
        if e.symbol in universe and e.status != "ERROR":
            groups[e.strategy_id].append(e)
    return {sid: stats(evs) for sid, evs in groups.items()}
