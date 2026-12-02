import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from tests.conftest import register
from tests.test_bot import NOW, add_signal, quote, running_bot, setup_market
from vektor.core.db import new_session
from vektor.modules.bot import service as bot_service
from vektor.modules.bot.models import BotEvent, Position
from vektor.modules.identity.models import User
from vektor.modules.notify.models import Notification
from vektor.modules.research import manage, selector
from vektor.modules.research.models import StrategyDecision, StrategyEvaluation, StrategyStage

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def facts(stage, evaluation="PASS", forward=(), demo=(), since=T0, evaluated_at=T0 + timedelta(days=1), days=30.0):
    return selector.Facts(stage, since, evaluation, evaluated_at, list(forward), list(demo), days)


# --- the rules --------------------------------------------------------------------------------------------


def test_only_a_pass_enters_and_paper_comes_before_demo():
    assert selector.decide(facts("none")) == ("paper", ["evaluation_pass"])
    assert selector.decide(facts("none", "WATCH")) == ("none", [])
    assert selector.decide(facts("paper", forward=[1.0] * 14)) == ("paper", [])  # not enough forward evidence yet
    good = [1.5, -1.0] * 7 + [1.5]  # 15 signals, PF 2.4, avg +0.33 R
    assert selector.decide(facts("paper", forward=good)) == ("demo", ["forward_confirmed"])
    # the same results within one week can be one market move: wait
    assert selector.decide(facts("paper", forward=good, days=6)) == ("paper", [])
    # positive on average but a weak profit factor: wait
    assert selector.decide(facts("paper", forward=[1.0, -1.0] * 7 + [1.6])) == ("paper", [])


def test_paper_that_does_not_hold_up_is_paused():
    assert selector.decide(facts("paper", forward=[-1.0, 0.5] * 4)) == ("paused", ["forward_negative"])
    assert selector.decide(facts("paper", "WATCH")) == ("paused", ["evaluation_lost_pass"])
    # small but positive forward edge below the bar: keep watching, do not promote
    assert selector.decide(facts("paper", forward=[1.0, -1.0] * 7 + [0.2])) == ("paper", [])


def test_demo_is_paused_on_real_damage_but_not_on_thinner_evidence():
    assert selector.decide(facts("demo", "WATCH")) == ("demo", [])
    assert selector.decide(facts("demo", "REJECT"))[0] == "paused"
    assert selector.decide(facts("demo", demo=[1.0] + [-1.0] * 6)) == ("paused", ["demo_losing_streak"])
    assert selector.decide(facts("demo", demo=[-1.5, 0.5, -1.5, 0.5, -1.5, 0.5, -1.5, -1.5])) == (
        "paused",
        ["demo_loss_limit"],
    )
    assert selector.decide(facts("demo", demo=[1.0, -1.0, -1.0, 1.0])) == ("demo", [])


def test_paused_comes_back_only_after_a_new_evaluation():
    assert selector.decide(facts("paused", evaluated_at=T0 - timedelta(days=1))) == ("paused", [])
    assert selector.decide(facts("paused", "WATCH")) == ("paused", [])
    assert selector.decide(facts("paused")) == ("paper", ["re_evaluated_pass"])


def test_the_selector_never_reaches_live():
    for stage in selector.STAGES:
        for ev in ("PASS", "WATCH", "REJECT", None):
            assert selector.decide(facts(stage, ev, forward=[2.0] * 20))[0] in selector.STAGES


# --- the pipeline -----------------------------------------------------------------------------------------


def evaluation(db, strategy, symbol, status, when, helps=False):
    db.add(
        StrategyEvaluation(
            run_id=uuid.uuid4(),
            strategy_id=strategy,
            strategy_version="1",
            symbol=symbol,
            params={},
            period_start=when,
            split_at=when,
            period_end=when,
            score=70.0 if status == "PASS" else 10.0,
            status=status,
            oos_trades=40,
            created_at=when,
            detail={"regime_filter": {"allowed": ["bullish/normal"], "helps": helps}},
        )
    )


def demo_owner(client):
    uid = register(client, interface_locale="ru").json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        setup_market(db)
        bot, _ = running_bot(db, owner)
        bot.mode, bot.strategies, bot.symbols = "demo", ["volatility_breakout"], ["SOL/USDT"]
        db.commit()
    return owner


def test_first_run_keeps_the_owners_demo_combination(client):
    owner = demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        db.commit()
        bot, _ = bot_service.get_or_create(db, owner)
        assert bot.auto_manage is True and bot.combos == ["volatility_breakout|SOL/USDT"]
        assert bot.mode == "demo" and bot.risk["risk_per_trade"] == "0.005"  # nothing else touched
        assert db.get(StrategyStage, ("volatility_breakout", "SOL/USDT")).stage == "demo"
        assert db.scalars(select(StrategyDecision)).one().reasons == ["configured_by_user"]
        assert db.get(StrategyStage, ("breakout", "BTC/USDT")).stage == "none"


def test_pass_goes_to_paper_and_a_reject_takes_demo_away(client):
    owner = demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        evaluation(db, "trend_pullback", "XRP/USDT", "PASS", T0 + timedelta(hours=1), helps=True)
        evaluation(db, "volatility_breakout", "SOL/USDT", "REJECT", T0 + timedelta(hours=1))
        changes = manage.manage(db, now=T0 + timedelta(hours=2))
        db.commit()
        assert {(d.strategy_id, d.stage_to) for d in changes} == {
            ("trend_pullback", "paper"),
            ("volatility_breakout", "paused"),
        }
        xrp = db.get(StrategyStage, ("trend_pullback", "XRP/USDT"))
        assert xrp.stage == "paper" and xrp.allowed_states == ["bullish/normal"]
        bot, _ = bot_service.get_or_create(db, owner)
        assert bot.combos == [] and bot.status == "RUNNING"  # stays on, but nothing qualifies: no new trades
        texts = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "research"))]
        assert any("приостановлена" in t and "REJECT" in t for t in texts)
        assert any("Paper" in t and "прошла оценку" in t for t in texts)


def test_bot_trades_only_selected_combinations(client):
    owner = demo_owner(client)
    with new_session() as db:
        bot, _ = bot_service.get_or_create(db, owner)
        bot.mode = "paper"
        bot.strategies, bot.symbols = ["trend_pullback"], ["BTC/USDT"]
        bot.combos = ["volatility_breakout|SOL/USDT"]  # the signal below is not among them
        add_signal(db)
        db.commit()
    with new_session() as db:
        bot, _ = bot_service.get_or_create(db, owner)
        bot_service.tick(db, bot, quote(), now=NOW)
        bot_service.tick(db, bot, quote(), now=NOW + timedelta(minutes=2))
        db.commit()
        assert db.scalars(select(Position)).first() is None
        blocked = db.scalars(select(BotEvent).where(BotEvent.message.like("%combination_not_selected%"))).all()
        assert len(blocked) == 1  # reported once, not on every tick
    with new_session() as db:
        bot, _ = bot_service.get_or_create(db, owner)
        bot.combos = None  # manual choice again: every selected strategy on every selected pair
        bot.last_tick_at = NOW - timedelta(minutes=30)
        db.commit()
        bot_service.tick(db, bot, quote(), now=NOW + timedelta(minutes=3))
        db.commit()
        assert db.scalars(select(Position)).one().strategy_id == "trend_pullback"


def test_switching_automatic_management_off_returns_to_manual_choice(client):
    owner = demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        db.commit()
    r = client.put("/api/bot", json={"auto_manage": False}).json()
    assert r["auto_manage"] is False and r["combos"] is None and r["strategies"] == ["volatility_breakout"]
    with new_session() as db:
        manage.manage(db, now=T0 + timedelta(hours=1))
        db.commit()
        assert bot_service.get_or_create(db, owner)[0].combos is None  # a manual bot is left alone
    assert client.get("/api/research/decisions").json()[0]["reasons"] == ["configured_by_user"]
