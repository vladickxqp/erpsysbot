"""Measured results of every strategy, from the documented comparisons in ROADMAP.md.

Numbers come from real Bybit candles (2022-11 … 2026-11, 15m base), in-sample 60 % / out-of-sample 40 %, with
fees and slippage. They are only updated by a new documented run, never by hand-tuning. The verdict uses the bar
the project set before testing: profit factor above 1 in both periods and at least 30 out-of-sample trades.
"""

PASS_BAR = {"min_profit_factor": 1.0, "min_oos_trades": 30}
SOURCE = "4-year comparison on 5 pairs, re-run 2026-12-01 after the strategy review (ROADMAP.md)"

# all five pairs together: trades, net result in USDT on a 100 USDT account
RESULTS = {
    "trend_pullback": {"in_sample": {"trades": 264, "net": -27.99}, "out_of_sample": {"trades": 125, "net": -11.82}},
    "breakout": {"in_sample": {"trades": 143, "net": -1.79}, "out_of_sample": {"trades": 42, "net": -1.47}},
    "mean_reversion": {"in_sample": {"trades": 51, "net": -14.15}, "out_of_sample": {"trades": 32, "net": -1.83}},
    "trend_momentum": {"in_sample": {"trades": 354, "net": -29.38}, "out_of_sample": {"trades": 221, "net": -18.13}},
    "volatility_breakout": {
        "in_sample": {"trades": 385, "net": -14.74},
        "out_of_sample": {"trades": 251, "net": -5.66},
    },
}

# the only combination that passed the bar, with its robustness check (2026-11-30)
BEST = {
    "volatility_breakout": {
        "symbol": "SOL/USDT",
        "in_sample": {"trades": 87, "net": 4.18, "profit_factor": 1.31},
        "out_of_sample": {"trades": 61, "net": 1.26, "profit_factor": 1.14, "max_drawdown_pct": 1.7},
        "robustness": {"variants": 15, "positive": 14},
    }
}

# candidate: passed the bar somewhere and is being tested forward; rejected: failed it everywhere
VERDICT = {
    "trend_pullback": "rejected",
    "breakout": "insufficient",
    "mean_reversion": "rejected",
    "trend_momentum": "rejected",
    "volatility_breakout": "candidate",
}

# 0–5 per quality, from the numbers above; explained on the page
SCORES = {
    "trend_pullback": {"result": 1, "robustness": 1, "frequency": 4, "drawdown": 2},
    "breakout": {"result": 2, "robustness": 1, "frequency": 2, "drawdown": 3},
    "mean_reversion": {"result": 1, "robustness": 1, "frequency": 2, "drawdown": 2},
    "trend_momentum": {"result": 0, "robustness": 1, "frequency": 5, "drawdown": 1},
    "volatility_breakout": {"result": 3, "robustness": 4, "frequency": 2, "drawdown": 4},
}


def for_strategy(strategy_id: str) -> dict:
    return {
        "verdict": VERDICT.get(strategy_id, "untested"),
        "all_pairs": RESULTS.get(strategy_id),
        "best": BEST.get(strategy_id),
        "scores": SCORES.get(strategy_id),
        "source": SOURCE,
    }
