"""Common pieces of every strategy: the decision record, the spec and cost-aware targets.

A strategy module provides:
- SPEC: StrategySpec
- Params: a frozen dataclass with fee_rate, slippage_rate (and optionally max_hold_hours)
- evaluate(h4, h1, m15, params) -> Decision  (closed candles with indicators only)
- exit_signal(h4, h1, params) -> str | None  (strategy invalidation while a position is open)
Strategies never size positions and never talk to an exchange; the Risk Manager decides.
"""

from dataclasses import asdict, dataclass, field

import pandas as pd


@dataclass(frozen=True)
class StrategySpec:
    id: str
    version: str
    name: str
    timeframes: tuple[str, ...]
    regimes: tuple[str, ...]
    description: str


@dataclass
class Check:
    name: str
    ok: bool
    value: float | None
    need: str


@dataclass
class Decision:
    action: str  # enter_long | none
    checks: list[Check] = field(default_factory=list)
    entry: float | None = None
    stop: float | None = None
    take: float | None = None
    rr_after_costs: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class Checks:
    """Collects conditions with their values for the decision inspector."""

    def __init__(self):
        self.items: list[Check] = []

    def add(self, name: str, ok, value, need: str) -> bool:
        v = None if value is None or pd.isna(value) else float(value)
        self.items.append(Check(name, bool(ok), v, need))
        return bool(ok)

    @property
    def all_ok(self) -> bool:
        return bool(self.items) and all(c.ok for c in self.items)


def last(df: pd.DataFrame | None):
    return None if df is None or df.empty else df.iloc[-1]


def round_trip_cost(entry: float, fee_rate: float, slippage_rate: float) -> float:
    """Fees and slippage on entry and exit, per unit."""
    return entry * 2 * (fee_rate + slippage_rate)


def net_target(entry: float, risk: float, cost: float, reward_risk: float) -> float:
    """Target price at which the net gain after costs equals reward_risk times the net loss at the stop."""
    return entry + reward_risk * (risk + cost) + cost


def net_rr(entry: float, stop: float, take: float, cost: float) -> float:
    risk = entry - stop
    return (take - entry - cost) / (risk + cost) if risk > 0 else 0.0
