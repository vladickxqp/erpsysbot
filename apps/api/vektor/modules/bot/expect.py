"""What the owner may expect from the combinations the bot trades, from their out-of-sample test results.

Trend strategies win a minority of trades and earn on the few large winners. Showing the numbers next to the
bot's own trades makes clear whether a stop-loss is normal or the strategy behaves worse than tested.

Per combination: share of winning trades, average win / average loss (payoff), expected result per trade in R
(win share * payoff - loss share; a loss counts as -1 R). For the whole set, a seeded simulation of the next
trades with those numbers: the chance of a losing streak and of being below zero after 10 and 30 trades.
"""

import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.modules.bot.models import Bot, Position
from vektor.modules.research.manage import _newest

STREAK = 5
RUNS = 4000


def _combo_stats(oos: dict) -> dict | None:
    trades, win_rate = oos.get("trades") or 0, oos.get("win_rate")
    avg_win, avg_loss = oos.get("avg_win"), oos.get("avg_loss")
    if not trades or win_rate is None or not avg_win or not avg_loss:
        return None
    p = win_rate / 100
    payoff = avg_win / abs(avg_loss)
    return {
        "tested_trades": trades,
        "win_rate": round(win_rate, 1),
        "payoff": round(payoff, 2),
        "expected_r": round(p * payoff - (1 - p), 3),
    }


def _own_r(db: Session, bot: Bot, strategy_id: str, symbol: str) -> list[float]:
    rows = db.scalars(
        select(Position)
        .where(
            Position.owner_id == bot.owner_id,
            Position.mode == bot.mode,
            Position.strategy_id == strategy_id,
            Position.symbol == symbol,
            Position.status == "closed",
        )
        .order_by(Position.closed_at)
    )
    return [float(p.pnl / p.initial_risk) for p in rows if p.pnl is not None and p.initial_risk]


def simulate(combos: list[dict], seed: int = 7) -> dict:
    """Trades drawn from the combinations in proportion to how often they traded in the test."""
    rng = random.Random(seed)  # noqa: S311 - a repeatable simulation, nothing secret
    weights = [c["tested_trades"] for c in combos]
    streak_hits = below_10 = below_30 = 0
    for _ in range(RUNS):
        total, run, hit = 0.0, 0, False
        for n in range(1, 31):
            c = rng.choices(combos, weights)[0]
            if rng.random() < c["win_rate"] / 100:
                total += c["payoff"]
                run = 0
            else:
                total -= 1
                run += 1
                if run >= STREAK and n <= 20:
                    hit = True
            if n == 10 and total < 0:
                below_10 += 1
        below_30 += total < 0
        streak_hits += hit
    return {
        "streak": STREAK,
        "streak_in_20": round(100 * streak_hits / RUNS),
        "below_after_10": round(100 * below_10 / RUNS),
        "below_after_30": round(100 * below_30 / RUNS),
    }


def report(db: Session, bot: Bot) -> dict:
    rows = []
    for item in bot.combos or []:
        strategy_id, symbol = item.split("|")
        ev = _newest(db, strategy_id, symbol)
        stats = _combo_stats((ev.detail or {}).get("out_of_sample") or {}) if ev else None
        if stats is None:
            continue
        own = _own_r(db, bot, strategy_id, symbol)
        rows.append(
            {
                "strategy_id": strategy_id,
                "symbol": symbol,
                **stats,
                "own_trades": len(own),
                "own_wins": sum(r > 0 for r in own),
                "own_r": round(sum(own), 2),
            }
        )
    if not rows:
        return {"combos": [], "portfolio": None}
    weight = sum(r["tested_trades"] for r in rows)
    portfolio = {
        "win_rate": round(sum(r["win_rate"] * r["tested_trades"] for r in rows) / weight, 1),
        "expected_r": round(sum(r["expected_r"] * r["tested_trades"] for r in rows) / weight, 3),
        "own_trades": sum(r["own_trades"] for r in rows),
        "own_wins": sum(r["own_wins"] for r in rows),
        "own_r": round(sum(r["own_r"] for r in rows), 2),
        **simulate(rows),
    }
    return {"combos": rows, "portfolio": portfolio}
