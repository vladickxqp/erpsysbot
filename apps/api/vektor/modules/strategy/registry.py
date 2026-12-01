"""All strategies by id. Adding a strategy = adding a module and one line here."""

from types import ModuleType

from vektor.modules.strategy import (
    breakout,
    donchian_trend,
    mean_reversion,
    trend_momentum,
    trend_pullback,
    volatility_breakout,
)

STRATEGIES: dict[str, ModuleType] = {
    trend_pullback.SPEC.id: trend_pullback,
    mean_reversion.SPEC.id: mean_reversion,
    trend_momentum.SPEC.id: trend_momentum,
    breakout.SPEC.id: breakout,
    volatility_breakout.SPEC.id: volatility_breakout,
    donchian_trend.SPEC.id: donchian_trend,
}


def get(strategy_id: str) -> ModuleType:
    if strategy_id not in STRATEGIES:
        raise KeyError(f"unknown strategy {strategy_id!r}")
    return STRATEGIES[strategy_id]
