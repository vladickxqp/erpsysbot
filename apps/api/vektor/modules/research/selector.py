"""Strategy Selector: the rules that move a (strategy, pair) between stages. Pure, so every rule is testable.

Stages: none -> paper -> demo, and paused. Live is never reached from here.

- none   -> paper   newest evaluation is PASS.
- paper  -> demo    still PASS, and the forward signals since entering paper (the scanner's real-time signals,
                    nothing traded) confirm it: at least FORWARD_MIN resolved and an average result of at least
                    FORWARD_MIN_R (R = multiples of the planned risk, before costs, so the bar is above zero).
- paper  -> paused  evaluation no longer PASS, or the forward signals came out below zero.
- demo   -> paused  evaluation REJECT; or in its own demo trades a losing streak of DEMO_MAX_STREAK or a total of
                    DEMO_MAX_LOSS_R or worse; or the forward signals turned clearly negative.
                    A demo combination whose evaluation drops to WATCH stays: the evidence got thinner, not wrong.
- paused -> paper   only after a NEW evaluation (made after the pause) is PASS again.

The selector never changes risk, mode, limits or leverage; it only decides which combinations may open trades.
"""

from dataclasses import dataclass, field
from datetime import datetime

FORWARD_MIN = 8
FORWARD_MIN_R = 0.1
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


def losing_streak(rs: list[float]) -> int:
    worst = run = 0
    for r in rs:
        run = run + 1 if r <= 0 else 0
        worst = max(worst, run)
    return worst


def summary(f: Facts) -> dict:
    fwd = f.forward_r
    return {
        "evaluation": f.evaluation,
        "forward_signals": len(fwd),
        "forward_avg_r": round(sum(fwd) / len(fwd), 3) if fwd else None,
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
        if len(f.forward_r) >= FORWARD_MIN and fwd_avg < 0:
            return "paused", ["forward_negative"]
        if len(f.forward_r) >= FORWARD_MIN and fwd_avg >= FORWARD_MIN_R:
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
        if len(f.forward_r) >= FORWARD_MIN and fwd_avg <= FORWARD_STOP_R:
            reasons.append("forward_negative")
        return ("paused", reasons) if reasons else ("demo", [])
    if f.stage == "paused":
        fresh = f.evaluated_at is not None and f.evaluated_at > f.since
        return ("paper", ["re_evaluated_pass"]) if fresh and f.evaluation == "PASS" else ("paused", [])
    return f.stage, []
