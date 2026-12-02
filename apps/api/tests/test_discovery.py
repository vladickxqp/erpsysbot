import random
import uuid
from dataclasses import asdict

import pytest
from sqlalchemy import select

from tests.conftest import register
from tests.test_research import fake_evaluate
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.modules.notify.models import Notification
from vektor.modules.research import discovery
from vektor.modules.research.models import DiscoveryExperiment
from vektor.modules.strategy import registry


def test_every_search_space_uses_real_parameters_and_contains_the_default():
    for sid, space in discovery.SPACE.items():
        base = asdict(registry.get(sid).Params())
        for name, values in space.items():
            assert name in base, (sid, name)
            assert base[name] in values and len(set(values)) == len(values), (sid, name)
            assert all(type(v) is type(base[name]) for v in values), (sid, name)


def test_variants_are_new_limited_and_never_the_default():
    rng = random.Random(1)  # noqa: S311
    first = discovery.variants("donchian_trend", set(), 6, rng)
    assert len(first) == 6 and len({discovery.key(v) for v in first}) == 6
    base = asdict(registry.get("donchian_trend").Params())
    assert all(any(base[k] != v for k, v in c.items()) for c in first)
    tried = {discovery.key(v) for v in first}
    again = discovery.variants("donchian_trend", tried, 100, rng)
    assert len(again) == 4 * 3 * 3 - 1 - 6 and not tried & {discovery.key(v) for v in again}
    assert discovery.variants("unknown", set(), 6, rng) == []


def test_only_a_profitable_setting_with_enough_trades_is_picked():
    rows = [
        {"id": 1, "trades": 12, "profit_factor": 3.0, "net_profit": 9.0},  # too few trades
        {"id": 2, "trades": 40, "profit_factor": 0.9, "net_profit": -2.0},
        {"id": 3, "trades": 45, "profit_factor": 1.2, "net_profit": 4.0},
        {"id": 4, "trades": 60, "profit_factor": 1.4, "net_profit": 3.0},
    ]
    assert discovery.pick(rows)["id"] == 4
    assert discovery.pick(rows[:2]) is None


def test_the_bar_rises_with_every_look_at_unseen_data():
    assert discovery.required_significance(0) == pytest.approx(0.80)
    assert discovery.required_significance(1) == pytest.approx(0.90)
    assert discovery.required_significance(3) == pytest.approx(0.95)
    good = {"status": "PASS", "score": 70.0, "significance": 0.88, "reasons": []}
    assert discovery.verdict(good, 55.0, 0) == ("CANDIDATE", [])
    assert discovery.verdict(good, 55.0, 1) == ("WATCH", ["not_significant_after_search"])
    assert discovery.verdict(good, 75.0, 0) == ("WATCH", ["not_better_than_default"])
    bad = {"status": "REJECT", "score": 20.0, "significance": 0.4, "reasons": ["loses_out_of_sample"]}
    assert discovery.verdict(bad, 10.0, 0) == ("REJECT", ["loses_out_of_sample"])


def test_search_stores_every_experiment_opens_unseen_data_once_and_never_repeats(client, monkeypatch):
    register(client, interface_locale="ru")
    run_id = uuid.uuid4()
    looked = []

    def fake_in_sample(df, inst, strategy_id, changes, market_kind="spot", funding=None):
        best = changes.get("entry_bars") == 30
        return {"trades": 40, "net_profit": 5.0 if best else -1.0, "profit_factor": 1.5 if best else 0.8}

    def fake_full(df, inst, strategy_id, params, funding=None, market_kind="spot"):
        looked.append(params)
        q = {"status": "PASS", "score": 71.0, "significance": 0.93, "reasons": [], "parts": {}, "monte_carlo": None}
        m = {"trades": 40, "net_profit": 5.0, "profit_factor": 1.5}
        return {"detail": {"quality": q, "in_sample": m, "out_of_sample": m}}

    monkeypatch.setattr(discovery, "_frame", lambda db, symbol: (None, None))
    monkeypatch.setattr(discovery, "in_sample", fake_in_sample)
    monkeypatch.setattr(discovery, "evaluate", fake_full)
    with new_session() as db:
        ev = fake_evaluate(db, run_id, "ETH/USDT", "donchian_trend")
        ev.status, ev.score = "WATCH", 55.0
        fake_evaluate(db, run_id, "SOL/USDT", "volatility_breakout")  # PASS: left alone
        fake_evaluate(db, run_id, "BTC/USDT", "breakout")  # score 12: too far away
        planned = discovery.start(db, run_id)
        db.commit()
    assert planned == discovery.VARIANTS
    while queue.run_one():
        pass
    with new_session() as db:
        rows = list(db.scalars(select(DiscoveryExperiment)))
        assert len(rows) == discovery.VARIANTS and {r.symbol for r in rows} == {"ETH/USDT"}
        tested = [r for r in rows if r.unseen_tested]
        assert len(tested) <= 1 and len(looked) == len(tested)
        for r in tested:
            assert r.status == "CANDIDATE" and r.params["entry_bars"] == 30 and r.detail["base_score"] == 55.0
        assert all(r.status == "REJECTED_IN_SAMPLE" and r.reasons for r in rows if not r.unseen_tested)
        assert any("🧪" in n.text for n in db.scalars(select(Notification).where(Notification.kind == "research")))
        keys = {r.params_key for r in rows}
        discovery.start(db, run_id)
        db.commit()
    while queue.run_one():
        pass
    with new_session() as db:
        rows = list(db.scalars(select(DiscoveryExperiment)))
        assert len(rows) == 2 * discovery.VARIANTS and len({r.params_key for r in rows}) == len(rows)
        assert keys < {r.params_key for r in rows}
    data = client.get("/api/research/discovery").json()
    assert len(data["rows"]) == 2 * discovery.VARIANTS and sum(data["counts"].values()) == len(data["rows"])
    assert data["rows"][0]["strategy_name"] == "Donchian Trend"


def test_a_lone_peak_is_not_a_candidate():
    n = discovery.neighbours("donchian_trend", {"entry_bars": 30})
    # one step in each searched parameter: entry 20/40, exit 5/15, stop 2.5 (2.0 is already the lowest)
    assert {"entry_bars": 20} not in n and {} in n  # 20 is the default: no change left
    assert {"entry_bars": 40} in n and {"entry_bars": 30, "exit_bars": 5} in n
    assert {"entry_bars": 30, "stop_atr": 2.5} in n
    win = {"trades": 40, "profit_factor": 1.3, "net_profit": 2.0}
    lose = {"trades": 40, "profit_factor": 0.8, "net_profit": -2.0}
    assert discovery.on_plateau([win, win, win, lose])
    assert not discovery.on_plateau([win, lose, lose, lose, win])
    assert not discovery.on_plateau([])
