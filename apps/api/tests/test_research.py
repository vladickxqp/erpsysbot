import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from tests.conftest import register
from tests.test_backtest import synthetic
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.modules.notify.models import Notification
from vektor.modules.research import scoring, service
from vektor.modules.research.models import StrategyEvaluation
from vektor.modules.risk.manager import Instrument
from vektor.modules.strategy import registry

WIN, LOSS = 1.0, -0.5


def test_basic_numbers_can_be_checked_by_hand():
    pnls = [2.0, -1.0, 3.0, -2.0]
    assert scoring.profit_factor(pnls) == pytest.approx(5 / 3)
    assert scoring.profit_factor([1.0]) == float("inf") and scoring.profit_factor([]) is None
    # 100 -> 102 -> 101 -> 104 -> 102: the deepest fall is 2 from the peak 104
    assert scoring.max_drawdown_pct(pnls, 100) == pytest.approx(2 / 104 * 100)
    m = scoring.trade_metrics(pnls, 100, years=2)
    assert m["trades"] == 4 and m["net_profit"] == 2 and m["win_rate"] == 50 and m["expectancy"] == 0.5
    assert m["avg_win"] == 2.5 and m["avg_loss"] == -1.5
    assert m["calmar"] == pytest.approx((2 / 100 * 100 / 2) / (2 / 104 * 100))
    assert scoring.trade_metrics([], 100, 1)["profit_factor"] is None


def test_losing_out_of_sample_is_rejected_whatever_the_past_looked_like():
    q = scoring.quality([WIN] * 40 + [LOSS] * 20, [WIN] * 10 + [LOSS] * 40)
    assert q["status"] == "REJECT" and q["reasons"] == ["loses_out_of_sample"]
    assert scoring.quality([WIN, LOSS] * 20, [])["reasons"] == ["no_oos_trades"]


def test_thin_evidence_is_watch_not_pass():
    q = scoring.quality([WIN] * 30 + [LOSS] * 30, [WIN] * 8 + [LOSS] * 6)  # profitable, but 14 unseen trades
    assert q["status"] == "WATCH" and "few_oos_trades" in q["reasons"]


def test_solid_evidence_passes_and_the_score_adds_up():
    q = scoring.quality(([WIN] * 3 + [LOSS] * 2) * 20, ([WIN] * 3 + [LOSS] * 2) * 14)
    assert q["status"] == "PASS" and q["reasons"] == []
    assert q["score"] == pytest.approx(sum(q["parts"].values()), abs=0.01) and 60 <= q["score"] <= 100
    assert q["significance"] > 0.95 and q["monte_carlo"]["profit_share"] > 0.9
    assert set(q["parts"]) == set(scoring.WEIGHTS) and sum(scoring.WEIGHTS.values()) == 100
    assert scoring.quality(([WIN] * 3 + [LOSS] * 2) * 20, ([WIN] * 3 + [LOSS] * 2) * 14) == q  # reproducible


def test_regime_filter_is_chosen_in_sample_and_judged_out_of_sample():
    is_trades = [("bullish/normal", 1.0)] * 12 + [("bullish/normal", -0.5)] * 6 + [("sideways/low", -1.0)] * 12
    oos = [("bullish/normal", 1.0)] * 8 + [("bullish/normal", -0.5)] * 4 + [("sideways/low", -1.0)] * 9
    f = scoring.regime_filter(is_trades, oos)
    assert f["allowed"] == ["bullish/normal"] and f["oos_trades"] == 12 and f["oos_net"] == 6.0
    assert f["oos_net_unfiltered"] == -3.0 and f["helps"] is True
    # a state that only looked good in the past does not get credit when it loses on unseen data
    bad = scoring.regime_filter(is_trades, [("bullish/normal", -1.0)] * 12 + [("sideways/low", 1.0)] * 12)
    assert bad["helps"] is False
    # too few in-sample trades in a state: it is not allowed, however good it looked
    assert scoring.regime_filter([("bullish/high", 5.0)] * 3, [("bullish/high", 5.0)] * 20)["allowed"] == []


def test_evaluate_measures_both_periods_on_real_engine_runs():
    inst = Instrument("BTC/USDT", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    out = service.evaluate(synthetic(days=150), inst, "trend_momentum")
    d = out["detail"]
    assert out["status"] in scoring.STATUSES and 0 <= out["score"] <= 100
    assert out["period_start"] < out["split_at"] < out["period_end"]
    assert d["all"]["trades"] == d["in_sample"]["trades"] + d["out_of_sample"]["trades"] == sum(d["exits"].values())
    assert sum(r["trades"] for r in d["by_regime"].values()) == d["all"]["trades"]
    assert sum(r["trades"] for r in d["by_trend"].values()) == d["all"]["trades"]
    assert set(d["by_volatility"]) <= {"high", "low", "expansion", "compression", "normal"}
    assert "allowed" in d["regime_filter"]
    assert d["data"]["gaps"] == 0 and d["data"]["candles"] == 150 * 96


def fake_evaluate(db, run_id, symbol, strategy_id):
    status = "PASS" if (symbol, strategy_id) == ("SOL/USDT", "volatility_breakout") else "REJECT"
    ev = StrategyEvaluation(
        run_id=run_id,
        strategy_id=strategy_id,
        strategy_version="1",
        symbol=symbol,
        params={},
        period_start=service.datetime.now(service.UTC),
        split_at=service.datetime.now(service.UTC),
        period_end=service.datetime.now(service.UTC),
        score=72.0 if status == "PASS" else 12.0,
        status=status,
        oos_trades=61,
        detail={
            "quality": {"reasons": []},
            # the passing combination earns in both periods, also with doubled slippage: its family holds
            "in_sample": {"net_profit": 5.0 if status == "PASS" else 0.0},
            "out_of_sample": {"net_profit": 4.0 if status == "PASS" else 0.0},
            "stress": {"slippage_x2": {"survives": True, "net_profit": 2.0 if status == "PASS" else 0.0}},
        },
    )
    db.add(ev)
    db.flush()
    return ev


def test_run_goes_through_the_queue_one_combination_at_a_time(client, monkeypatch):
    monkeypatch.setattr(service, "evaluate_and_store", fake_evaluate)
    register(client, interface_locale="ru")
    client.put("/api/bot", json={"strategies": ["volatility_breakout"], "symbols": ["SOL/USDT"]})
    assert client.post("/api/research/run").json()["started"] is True
    assert client.post("/api/research/run").json() == {"started": False}  # one run at a time
    with new_session() as db:
        assert service.schedule_if_due(db) is False
    steps = 0
    while queue.run_one():
        steps += 1
    r = client.get("/api/research/ranking").json()
    total = 5 * len(registry.research_ids())  # five coins, every strategy long and short
    assert len(r["rows"]) == total and steps >= total and r["running"] is False
    top = r["rows"][0]
    assert (top["strategy"], top["symbol"], top["status"], top["deployed"]) == (
        "volatility_breakout",
        "SOL/USDT",
        "PASS",
        "paper",
    )
    assert r["rows"][1]["deployed"] is None
    with new_session() as db:
        notes = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "research"))]
        summary = next(t for t in notes if str(total) in t and "PASS" in t)
        assert "Volatility Breakout SOL" in summary
        assert any("Demo" in t for t in notes)  # the selector acted on the new PASS right after the run
        assert service.schedule_if_due(db) is False  # fresh results: nothing to do for a week


def test_changed_verdict_is_reported_and_history_is_kept(client, monkeypatch):
    monkeypatch.setattr(service, "evaluate_and_store", fake_evaluate)
    register(client)
    with new_session() as db:
        old = fake_evaluate(db, uuid.uuid4(), "SOL/USDT", "volatility_breakout")
        old.status = "WATCH"
        service.start_run(db, ["SOL/USDT"], ["volatility_breakout"])
        db.commit()
    while queue.run_one():
        pass
    with new_session() as db:
        assert len(db.scalars(select(StrategyEvaluation)).all()) == 2
        notes = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "research"))]
        assert any("WATCH → PASS" in t for t in notes)
    assert len(client.get("/api/research/ranking").json()["rows"]) == 1  # only the newest per combination


def test_failed_evaluation_is_stored_and_the_run_continues(client):
    register(client)
    with new_session() as db:  # no candles in the test database
        service.start_run(db, ["SOL/USDT"], ["breakout", "mean_reversion"])
        db.commit()
    while queue.run_one():
        pass
    rows = client.get("/api/research/ranking").json()["rows"]
    assert [r["status"] for r in rows] == ["ERROR", "ERROR"] and "no market data" in rows[0]["error"]


def test_cost_stress_and_walk_forward_can_be_checked_by_hand():
    # two trades of 100 turnover each: +1.0 and -0.4; 0.25 % extra per side costs 0.25 per trade
    s = scoring.cost_stress([(100.0, 1.0), (100.0, -0.4)], 0.0025)
    assert s["net_profit"] == pytest.approx(0.1) and s["survives"] is True
    assert s["profit_factor"] == pytest.approx(0.75 / 0.65)
    assert scoring.cost_stress([(100.0, 0.2)], 0.0025)["survives"] is False
    assert scoring.cost_stress([], 0.001)["survives"] is False
    w = scoring.walk_forward([(0.0, 1.0), (0.1, -0.5), (0.3, -1.0), (0.6, 2.0), (1.0, 0.5)])
    assert [p["trades"] for p in w["folds"]] == [2, 1, 1, 1] and (w["positive"], w["of"]) == (3, 4)
    assert w["folds"][0]["net_profit"] == 0.5 and w["folds"][3]["net_profit"] == 0.5


def test_evaluate_reports_stress_and_walk_forward():
    inst = Instrument("BTC/USDT", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    d = service.evaluate(synthetic(days=150), inst, "trend_momentum")["detail"]
    assert sum(p["trades"] for p in d["walk_forward"]["folds"]) == d["all"]["trades"]
    plain, hard = d["out_of_sample"]["net_profit"], d["stress"]["costs_x2"]["net_profit"]
    assert hard <= d["stress"]["slippage_x2"]["net_profit"] <= plain


def test_short_side_is_measured_with_the_same_evaluation():
    assert registry.split("donchian_trend.short") == ("donchian_trend", "short")
    assert registry.get("donchian_trend.short") is registry.get("donchian_trend")
    assert len(registry.research_ids()) == 2 * len(registry.STRATEGIES)
    inst = Instrument("BTC/USDT", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    out = service.evaluate(synthetic(days=150, drift=-0.00012), inst, "trend_momentum.short")
    d = out["detail"]
    assert out["status"] in scoring.STATUSES and d["all"]["trades"] > 0
    assert d["all"]["trades"] == d["in_sample"]["trades"] + d["out_of_sample"]["trades"]


def test_market_phases_show_the_state_and_what_worked_in_that_trend(client):
    from vektor.modules.signals.models import MarketState

    register(client)
    with new_session() as db:
        now = service.datetime.now(service.UTC)
        db.add(MarketState(exchange="bybit", symbol="SOL/USDT", state="bearish/compression", since=now))
        ev = fake_evaluate(db, uuid.uuid4(), "SOL/USDT", "donchian_trend.short")
        ev.detail = {
            "quality": {"reasons": []},
            "by_trend": {"bearish": {"trades": 12, "net_profit": 3.5, "profit_factor": 1.6}},
        }
        db.commit()
    rows = {r["symbol"]: r for r in client.get("/api/market/phases").json()}
    sol = rows["SOL/USDT"]
    assert sol["state"] == "bearish/compression" and sol["history"][0]["strategy"] == "donchian_trend.short"
    assert rows["BTC/USDT"]["state"] is None and rows["BTC/USDT"]["history"] == []


def test_long_side_can_be_measured_on_futures():
    inst = Instrument("BTC/USDT", D("0.00001"), D("0.00001"), D("5"), D("0.01"))
    df = synthetic(days=150)
    spot = service.evaluate(df, inst, "trend_momentum")
    perp = service.evaluate(df, inst, "trend_momentum", market_kind="perp")
    assert perp["detail"]["all"]["trades"] > 0 and spot["detail"]["all"]["trades"] > 0
    assert perp["detail"]["all"]["net_profit"] != spot["detail"]["all"]["net_profit"]  # other fees and sizes
