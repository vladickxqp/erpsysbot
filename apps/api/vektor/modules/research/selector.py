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

FORWARD_MIN = 15
FORWARD_MIN_DAYS = 21
FORWARD_MIN_R = 0.1
FORWARD_MIN_PF = 1.3
FORWARD_PAUSE_MIN = 8  # clear losses pause a combination earlier than gains can promote it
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


def decide(f: Facts) -> tuple[str, list[str]]:
    """New stage and the reasons. Same stage and no reasons = nothing to do."""
    fwd_avg = sum(f.forward_r) / len(f.forward_r) if f.forward_r else None
    if f.stage == "none":
        return ("paper", ["evaluation_pass"]) if f.evaluation == "PASS" else ("none", [])
    if f.stage == "paper":
        if f.evaluation != "PASS":
            return "paused", ["evaluation_lost_pass"]
        if len(f.forward_r) >= FORWARD_PAUSE_MIN and fwd_avg < 0:
            return "paused", ["forward_negative"]
        if (
            len(f.forward_r) >= FORWARD_MIN
            and f.forward_days >= FORWARD_MIN_DAYS
            and fwd_avg >= FORWARD_MIN_R
            and (profit_factor_r(f.forward_r) or 0) >= FORWARD_MIN_PF
        ):
            return "demo", ["forward_confirmed"]
        return "paper", []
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
        return ("paper", ["re_evaluated_pass"]) if fresh and f.evaluation == "PASS" else ("paused", [])
    return f.stage, []
