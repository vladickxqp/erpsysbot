"""All strategies by id. Adding a strategy = adding a module and one line here."""

from types import ModuleType

from vektor.modules.strategy import (
    breakout,
    donchian_slow,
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
    donchian_slow.SPEC.id: donchian_slow,
}


SHORT = ".short"  # research id of a strategy's short side: the long rules on the mirrored price


def split(strategy_id: str) -> tuple[str, str]:
    """ "donchian_trend.short" -> ("donchian_trend", "short"); a plain id is the long side."""
    if strategy_id.endswith(SHORT):
        return strategy_id[: -len(SHORT)], "short"
    return strategy_id, "long"


def research_ids() -> list[str]:
    """Everything the research runs measure: every strategy long and short."""
    return [*STRATEGIES, *(sid + SHORT for sid in STRATEGIES)]


def get(strategy_id: str) -> ModuleType:
    base, _ = split(strategy_id)
    if base not in STRATEGIES:
        raise KeyError(f"unknown strategy {strategy_id!r}")
    return STRATEGIES[base]
