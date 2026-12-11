"""A strategy judged on all coins at once, against the luck of picking winners.

Every week several hundred (strategy, coin, side) combinations are tested and the best are kept. Among so many,
some look good by chance, and the "unseen" part of the history is no longer unseen once it is used to choose.
The remedy is to ask the question once per strategy instead of once per combination: do its rules earn on ALL
coins together? A strategy with a real edge shows it across the market; a lucky combination stands alone.

A family (strategy and side) is robust when, summed over every coin of the universe,
- the in-sample result is positive, and
- the out-of-sample result stays positive with slippage doubled (the same robustness rule as for one combination).
Only combinations of robust families go straight to Demo; a PASS in another family is forward-tested in Paper.

Entering needs a margin on top (entry_ok): at least ENTRY_KEEP of the out-of-sample profit must survive the
doubled slippage. A family whose stressed sum sits a hair above zero would otherwise cross the line with every
new coin or week of data; combinations already in Demo stay until the stressed sum falls to zero or below.

A family is proven when it is robust and the pooled result is positive with a weekly confidence of at least
PROVEN_CONFIDENCE in each period on its own (an edge that shows in one stretch of history only may be that
stretch's market, not the rules), on at least PROVEN_MIN_TRADES unseen trades. A proven family trades on every
coin of the universe: the evidence is the family's, so no coin has to pass alone (slow strategies never could).

Significance: the share of resampled histories (whole calendar weeks drawn with replacement, because trades of
different coins in the same week rise and fall together) in which the pooled out-of-sample result is positive.
It is information for the owner and part of what real money would need; it is not required for Demo.
"""

import random
from collections import defaultdict

from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.modules.research.models import StrategyEvaluation

ENTRY_KEEP = 0.25  # share of the unseen profit that must be left with slippage doubled before a family admits

WEEK = 7 * 86400
MIN_WEEKS = 20
PROVEN_CONFIDENCE = 0.80
PROVEN_MIN_TRADES = 50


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
    gains = losses = wins_n = 0.0
    pooled, pooled_is, complete = [], [], True
    for e in evaluations:
        o = (e.detail or {}).get("out_of_sample") or {}
        n, win_rate = o.get("trades") or 0, o.get("win_rate") or 0.0
        wins = n * win_rate / 100
        wins_n += wins
        gains += wins * (o.get("avg_win") or 0.0)
        losses += (n - wins) * abs(o.get("avg_loss") or 0.0)
        rows = ((e.detail or {}).get("trades") or {}).get("out_of_sample")
        if rows is None:
            complete = complete and not n  # an evaluation from before trades were kept
        else:
            pooled += [(int(ts), float(pnl)) for ts, pnl in rows]
            pooled_is += [
                (int(ts), float(pnl)) for ts, pnl in ((e.detail or {}).get("trades") or {}).get("in_sample") or []
            ]
    trades = int(sum(_num(e.detail, "out_of_sample", "trades") for e in evaluations))
    robust = sum(ins) > 0 and stress > 0
    entry_ok = robust and sum(oos) > 0 and stress >= ENTRY_KEEP * sum(oos)
    significance = weekly_significance(pooled) if complete else None
    significance_is = weekly_significance(pooled_is) if complete else None
    # per trade in R: share of winners times average win over average loss, minus the share of losers
    expected_r = None
    if trades and wins_n and losses > 0 and trades > wins_n:
        payoff = (gains / wins_n) / (losses / (trades - wins_n))
        expected_r = round(wins_n / trades * payoff - (1 - wins_n / trades), 3)
    return {
        "coins": coins,
        "coins_oos_positive": sum(v > 0 for v in oos),
        "coins_both_positive": sum(a > 0 and b > 0 for a, b in zip(ins, oos, strict=True)),
        "oos_trades": trades,
        "in_sample_net": round(sum(ins), 2),
        "oos_net": round(sum(oos), 2),
        "oos_net_slippage_x2": round(stress, 2),
        "oos_profit_factor": round(gains / losses, 2) if losses > 0 else None,
        "significance": significance,
        "in_sample_significance": significance_is,
        "expected_r": expected_r,
        "robust": robust,
        "entry_ok": entry_ok,
        "proven": bool(
            robust
            and trades >= PROVEN_MIN_TRADES
            and significance is not None
            and significance >= PROVEN_CONFIDENCE
            and significance_is is not None
            and significance_is >= PROVEN_CONFIDENCE
        ),
        "passes": sum(e.status == "PASS" for e in evaluations),
    }


_cache: tuple[tuple, dict[str, dict]] | None = None


def families(db: Session, rows: list[StrategyEvaluation] | None = None) -> dict[str, dict]:
    """Every strategy side over the coins of the current universe. Recomputed only when evaluations changed."""
    global _cache
    from vektor.modules.research.service import latest

    universe = frozenset(get_settings().symbols)
    rows = rows if rows is not None else latest(db)
    key = (
        universe,
        len(rows),
        max((e.created_at for e in rows), default=None),
        max((e.id for e in rows), default=None),
    )
    if _cache is not None and _cache[0] == key:
        return _cache[1]
    groups: dict[str, list[StrategyEvaluation]] = defaultdict(list)
    for e in rows:
        if e.symbol in universe and e.status != "ERROR":
            groups[e.strategy_id].append(e)
    out = {sid: stats(evs) for sid, evs in groups.items()}
    _cache = (key, out)
    return out
