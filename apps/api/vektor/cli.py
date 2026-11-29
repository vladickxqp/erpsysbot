"""Operator commands: `python -m vektor.cli sync` and `python -m vektor.cli backtest BTC/USDT`."""

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta

from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.registry import load_modules


def cmd_sync(args) -> None:
    from vektor.modules.marketdata import service

    settings = get_settings()
    ex = service.client(settings.exchange)
    symbols = args.symbols or settings.symbols
    now = datetime.now(UTC)
    with new_session() as db:
        service.sync_instruments(db, ex, symbols)
        db.commit()
        for symbol in symbols:
            for tf in args.timeframes:
                added = service.sync_candles(
                    db, ex, symbol, tf, since=now - timedelta(days=args.days), now=now
                )
                db.commit()
                print(f"{symbol} {tf}: +{added}", flush=True)


def cmd_backtest(args) -> None:
    from vektor.modules.backtest import engine
    from vektor.modules.marketdata import service
    from vektor.modules.marketdata.models import Instrument as InstrumentRow
    from vektor.modules.risk.manager import Instrument
    from vektor.modules.strategy.trend_momentum import Params

    settings = get_settings()
    with new_session() as db:
        df = service.candles_frame(db, settings.exchange, args.symbol, "15m")
        row = db.get(InstrumentRow, (settings.exchange, args.symbol))
    if df.empty or row is None:
        sys.exit("no data: run `python -m vektor.cli sync` first")
    inst = Instrument(args.symbol, row.qty_step, row.min_qty, row.min_notional, row.price_tick)
    split = df.index[0] + (df.index[-1] - df.index[0]) * args.train_share
    params = Params(fee_rate=args.fee, slippage_rate=args.slippage)
    out = {
        "symbol": args.symbol,
        "candles": len(df),
        "from": str(df.index[0]),
        "to": str(df.index[-1]),
        "fee_rate": args.fee,
        "slippage_rate": args.slippage,
        "initial": args.capital,
    }
    for name, start, end in (("in_sample", None, split), ("out_of_sample", split, None)):
        r = engine.run(df, params, instrument=inst, initial=args.capital, start=start, end=end)
        out[name] = {
            "period_start": str(start or df.index[0]),
            "period_end": str(end or df.index[-1]),
            "signals": r.signals,
            "refused": r.refused,
            **r.metrics,
        }
    print(json.dumps(out, indent=2, default=str))


def cmd_diagnose(args) -> None:
    """How often each entry condition holds on its own, and which one blocks the most near-misses."""
    from collections import Counter

    from vektor.modules.analysis.indicators import add_all
    from vektor.modules.analysis.regime import detect
    from vektor.modules.backtest.engine import H1, H4, M15, resample
    from vektor.modules.marketdata import service
    from vektor.modules.strategy.trend_momentum import Params, evaluate

    settings = get_settings()
    with new_session() as db:
        df = service.candles_frame(db, settings.exchange, args.symbol, "15m")
    h1, h4, f15 = add_all(resample(df, "1h")), add_all(resample(df, "4h")), add_all(df)
    passed, blockers, regimes, total, all_ok = Counter(), Counter(), Counter(), 0, 0
    for i, close_time in enumerate(h1.index + H1):
        h4c = h4.iloc[: h4.index.searchsorted(close_time - H4, side="right")]
        m15c = f15.iloc[: f15.index.searchsorted(close_time - M15, side="right")]
        d = evaluate(h4c, h1.iloc[: i + 1], m15c, Params())
        if any(c.name == "data" for c in d.checks):
            continue
        total += 1
        regimes[detect(h4c).trend] += 1
        failed = [c.name for c in d.checks if not c.ok]
        for c in d.checks:
            passed[c.name] += c.ok
        if not failed:
            all_ok += 1
        elif len(failed) == 1:
            blockers[failed[0]] += 1
    print(
        json.dumps(
            {
                "symbol": args.symbol,
                "hours_evaluated": total,
                "all_conditions_met": all_ok,
                "pass_rate_pct": {k: round(v / total * 100, 1) for k, v in passed.items()},
                "only_failing_condition": dict(blockers.most_common()),
                "regime_4h_share_pct": {k: round(v / total * 100, 1) for k, v in regimes.items()},
            },
            indent=2,
        )
    )


def main() -> None:
    load_modules()
    parser = argparse.ArgumentParser(prog="vektor")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync", help="download public candles")
    s.add_argument("--symbols", nargs="*")
    s.add_argument("--timeframes", nargs="*", default=["15m", "1h", "4h", "1d"])
    s.add_argument("--days", type=int, default=400)
    s.set_defaults(fn=cmd_sync)
    b = sub.add_parser("backtest", help="run the trend strategy on stored 15m candles")
    b.add_argument("symbol")
    b.add_argument("--capital", type=float, default=100.0)
    b.add_argument("--fee", type=float, default=0.001)
    b.add_argument("--slippage", type=float, default=0.0005)
    b.add_argument("--train-share", type=float, default=0.6)
    b.set_defaults(fn=cmd_backtest)
    g = sub.add_parser("diagnose", help="pass rate of every entry condition")
    g.add_argument("symbol")
    g.set_defaults(fn=cmd_diagnose)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
