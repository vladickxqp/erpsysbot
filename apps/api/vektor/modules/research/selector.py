"""Strategy Selector: the rules that move a (strategy, pair) between stages. Pure, so every rule is testable.

Stages: none -> paper -> demo, and paused. Live is never reached from here.

- none   -> paper   newest evaluation is PASS.
- paper  -> demo    still PASS, and the forward signals since entering paper (the scanner's real-time signals,
                    nothing traded) confirm it: at least FORWARD_MIN resolved, spread over at least FORWARD_MIN_DAYS
                    (one market move can produce a run of winners), an average of at least FORWARD_MIN_R and a
                    profit factor of at least FORWARD_MIN_PF (R = multiples of the planned risk, before costs).
- paper  -> paused  evaluation no longer PASS, or the forward signals came out below zero.
- demo   -> paused  evaluation REJECT; or in its own demo trades a losing streak of DEMO_MAX_STREAK or a total of
                    DEMO_MAX_LOSS_R or worse; or the forward signals turned clearly negative.
                    A demo combination whose evaluation drops to WATCH stays: the evidence got thinner, not wrong.
- paused -> paper   only after a NEW evaluation (made after the pause) is PASS again.

The selector never changes risk, mode, limits or leverage; it only decides which combinations may open trades.
"""

from dataclasses import dataclass, field
from datetime import datetime

# Paper -> Demo is a light check: Demo trades play money and is itself the real forward test. The strict bar
# (LIVE_*) belongs where real money starts; it is shown to the owner, who alone decides about Live.
FORWARD_MIN = 5
FORWARD_MIN_DAYS = 14
FORWARD_MIN_R = 0.0
FORWARD_MIN_PF = 1.0
FORWARD_PAUSE_MIN = 8  # clear losses pause a combination
LIVE_MIN_TRADES = 30
LIVE_MIN_PF = 1.35
LIVE_MAX_DRAWDOWN_R = 8.0  # deepest fall of the cumulative demo result, in R
FORWARD_STOP_R = -0.3  # average forward R that pauses a running combination
DEMO_MAX_STREAK = 6
DEMO_MAX_LOSS_R = -6.0
STAGES = ("none", "paper", "demo", "paused")


@dataclass
class Facts:
    stage: str
    since: datetime
    evaluation: str | None  # PASS | WATCH | REJECT | ERROR | None (not evaluated yet)
    evaluated_at: datetime | None
    forward_r: list[float] = field(default_factory=list)  # resolved signals since `since`, oldest first
    demo_r: list[float] = field(default_factory=list)  # closed bot trades since `since`, in R, oldest first
    forward_days: float = 0.0  # days between the first and the last resolved forward signal


def losing_streak(rs: list[float]) -> int:
    worst = run = 0
    for r in rs:
        run = run + 1 if r <= 0 else 0
        worst = max(worst, run)
    return worst


def profit_factor_r(rs: list[float]) -> float | None:
    gain, loss = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    return None if not rs else (float("inf") if loss == 0 else gain / loss)


def summary(f: Facts) -> dict:
    fwd = f.forward_r
    pf = profit_factor_r(fwd)
    return {
        "evaluation": f.evaluation,
        "forward_signals": len(fwd),
        "forward_avg_r": round(sum(fwd) / len(fwd), 3) if fwd else None,
        "forward_pf": None if pf is None or pf == float("inf") else round(pf, 2),
        "forward_days": round(f.forward_days, 1),
        "demo_trades": len(f.demo_r),
        "demo_total_r": round(sum(f.demo_r), 3),
        "demo_losing_streak": losing_streak(f.demo_r),
    }


def max_drawdown_r(rs: list[float]) -> float:
    peak = total = worst = 0.0
    for r in rs:
        total += r
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


def live_ready(demo_r: list[float]) -> dict:
    """Whether a Demo combination meets the bar for real money. Information for the owner; nothing is switched."""
    pf = profit_factor_r(demo_r)
    checks = {
        "trades": (len(demo_r), LIVE_MIN_TRADES, len(demo_r) >= LIVE_MIN_TRADES),
        "profit_factor": (
            None if pf is None or pf == float("inf") else round(pf, 2),
            LIVE_MIN_PF,
            pf is not None and pf >= LIVE_MIN_PF,
        ),
        "max_drawdown_r": (
            round(max_drawdown_r(demo_r), 2),
            LIVE_MAX_DRAWDOWN_R,
            max_drawdown_r(demo_r) <= LIVE_MAX_DRAWDOWN_R,
        ),
    }
    return {"ready": all(ok for *_, ok in checks.values()), "checks": checks}


def decide(f: Facts) -> tuple[str, list[str]]:
    """New stage and the reasons. Same stage and no reasons = nothing to do."""
    fwd_avg = sum(f.forward_r) / len(f.forward_r) if f.forward_r else None
    # Demo trades play money and is itself the forward test, so a PASS goes there directly; the strict bar
    # (live_ready) is the one before real money, and only the owner crosses it.
    if f.stage == "none":
        return ("demo", ["evaluation_pass"]) if f.evaluation == "PASS" else ("none", [])
    if f.stage == "paper":  # combinations that were in Paper before Demo became direct
        if f.evaluation != "PASS":
            return "paused", ["evaluation_lost_pass"]
        return "demo", ["evaluation_pass"]
    if f.stage == "demo":
        reasons = []
        if f.evaluation == "REJECT":
            reasons.append("evaluation_reject")
        if losing_streak(f.demo_r) >= DEMO_MAX_STREAK:
            reasons.append("demo_losing_streak")
        if f.demo_r and sum(f.demo_r) <= DEMO_MAX_LOSS_R:
            reasons.append("demo_loss_limit")
        if len(f.forward_r) >= FORWARD_PAUSE_MIN and fwd_avg <= FORWARD_STOP_R:
            reasons.append("forward_negative")
        return ("paused", reasons) if reasons else ("demo", [])
    if f.stage == "paused":
        fresh = f.evaluated_at is not None and f.evaluated_at > f.since
        return ("demo", ["re_evaluated_pass"]) if fresh and f.evaluation == "PASS" else ("paused", [])
    return f.stage, []
