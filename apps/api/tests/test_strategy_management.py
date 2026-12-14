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


def facts(
    stage, evaluation="PASS", forward=(), demo=(), since=T0, evaluated_at=T0 + timedelta(days=1), days=30.0, **more
):
    return selector.Facts(stage, since, evaluation, evaluated_at, list(forward), list(demo), days, **more)


# --- the rules --------------------------------------------------------------------------------------------


def test_only_a_pass_enters_and_goes_straight_to_demo():
    assert selector.decide(facts("none")) == ("demo", ["evaluation_pass"])
    assert selector.decide(facts("none", "WATCH")) == ("none", [])
    assert selector.decide(facts("none", "WATCH", score=65.0)) == ("none", [])
    assert selector.decide(facts("paper")) == ("demo", ["evaluation_pass"])
    assert selector.decide(facts("paper", "WATCH")) == ("paused", ["evaluation_lost_pass"])  # no score: not worth it


def test_thin_or_fragile_evidence_is_forward_tested_in_paper_first():
    # a WATCH with good numbers and a PASS that dies with doubled slippage watch real-time signals before Demo
    assert selector.decide(facts("none", "WATCH", score=78.0)) == ("paper", ["forward_test"])
    assert selector.decide(facts("none", fragile=True)) == ("paper", ["forward_test"])
    waiting = facts("paper", "WATCH", score=78.0, forward=[1.0, -1.0] * 3)
    assert selector.decide(waiting) == ("paper", [])
    # ten signals over a month, +0.5 R on average, profit factor 2: confirmed
    good = facts("paper", "WATCH", score=78.0, forward=[2.0, -1.0] * 5, days=30.0)
    assert selector.decide(good) == ("demo", ["forward_confirmed"])
    # the same numbers within one week are one market move, not a confirmation
    assert selector.decide(facts("paper", "WATCH", score=78.0, forward=[2.0, -1.0] * 5, days=6.0)) == ("paper", [])
    bad = facts("paper", "WATCH", score=78.0, forward=[-1.0, 0.2] * 4)
    assert selector.decide(bad) == ("paused", ["forward_negative"])
    assert selector.decide(facts("paper", "WATCH", score=55.0)) == ("paused", ["evaluation_lost_pass"])
    assert selector.decide(facts("paper", "REJECT", score=78.0)) == ("paused", ["evaluation_reject"])


def test_a_fragile_demo_combination_goes_back_to_the_forward_test_unless_confirmed():
    assert selector.decide(facts("demo", fragile=True)) == ("paper", ["fragile_to_costs"])
    assert selector.decide(facts("demo", fragile=True, confirmed=True)) == ("demo", [])
    assert selector.decide(facts("paused", fragile=True)) == ("paper", ["forward_test"])


def test_demo_with_clearly_negative_real_time_signals_is_paused():
    # average -0.4 R over 8 signals, below the -0.3 R line
    assert selector.decide(facts("demo", forward=[-1.0, 0.2] * 4)) == ("paused", ["forward_negative"])
    assert selector.decide(facts("demo", forward=[1.0, -1.0] * 4)) == ("demo", [])


def test_live_readiness_is_strict_and_only_information():
    assert not selector.live_ready([1.0] * 10)["ready"]  # too few trades
    good = [2.0, -1.0] * 15
    r = selector.live_ready(good)
    assert r["ready"] and r["checks"]["trades"][0] == 30 and r["checks"]["profit_factor"][0] == 2.0
    weak = [1.2, -1.0] * 15  # PF 1.2
    assert not selector.live_ready(weak)["ready"]
    deep = [-1.0] * 9 + [2.0] * 21  # 9 R fall before recovering
    assert not selector.live_ready(deep)["ready"] and selector.max_drawdown_r(deep) == 9.0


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
    assert selector.decide(facts("paused")) == ("demo", ["re_evaluated_pass"])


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
            detail={
                "regime_filter": {"allowed": ["bullish/normal"], "helps": helps},
                # the family (here: this one coin) earns in both periods, also with doubled slippage
                "in_sample": {"net_profit": 5.0},
                "out_of_sample": {"net_profit": 4.0},
                "stress": {"slippage_x2": {"survives": True, "net_profit": 2.0}},
            },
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
            ("trend_pullback", "demo"),
            ("volatility_breakout", "paused"),
        }
        xrp = db.get(StrategyStage, ("trend_pullback", "XRP/USDT"))
        assert xrp.stage == "demo" and xrp.allowed_states == ["bullish/normal"]
        bot, _ = bot_service.get_or_create(db, owner)
        assert bot.combos == ["trend_pullback|XRP/USDT"] and bot.status == "RUNNING"
        texts = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "research"))]
        assert any("приостановлена" in t and "REJECT" in t for t in texts)
        assert any("Demo" in t and "прошла оценку" in t for t in texts)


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


def test_fragile_pass_is_forward_tested_and_the_better_combination_ranks_first(client):
    demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        when = T0 + timedelta(hours=1)
        for strategy, symbol, survives, win_rate in (
            ("trend_pullback", "XRP/USDT", True, 40.0),
            ("breakout", "XRP/USDT", False, 30.0),
        ):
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
                    score=70.0,
                    status="PASS",
                    oos_trades=40,
                    created_at=when,
                    detail={
                        "stress": {"slippage_x2": {"survives": survives, "net_profit": 2.0 if survives else -1.0}},
                        "in_sample": {"net_profit": 5.0},
                        "out_of_sample": {
                            "net_profit": 4.0,
                            "trades": 40,
                            "win_rate": win_rate,
                            "avg_win": 1.0,
                            "avg_loss": -0.5,
                        },
                    },
                )
            )
        changes = manage.manage(db, now=T0 + timedelta(hours=2))
        db.commit()
        assert {(d.strategy_id, d.stage_to, d.reasons[0]) for d in changes} == {
            ("trend_pullback", "demo", "evaluation_pass"),
            ("breakout", "paper", "forward_test"),
        }
        # 40 % winners at 2:1 = +0.2 R, 30 % winners at 2:1 = -0.1 R
        assert round(manage.expected_r(db, "trend_pullback", "XRP/USDT"), 2) == 0.2
        assert round(manage.expected_r(db, "breakout", "XRP/USDT"), 2) == -0.1
        assert manage.expected_r(db, "mean_reversion", "XRP/USDT") == 0.0


def test_a_pass_in_a_family_that_does_not_earn_is_forward_tested_not_traded():
    assert selector.decide(facts("none", family_ok=False)) == ("paper", ["forward_test"])
    assert selector.decide(facts("paper", family_ok=False)) == ("paper", [])
    assert selector.decide(facts("demo", family_ok=False)) == ("paper", ["family_unproven"])
    assert selector.decide(facts("demo", family_ok=False, confirmed=True)) == ("demo", [])
    assert selector.decide(facts("paused", family_ok=False)) == ("paper", ["forward_test"])


def test_a_family_a_hair_above_zero_admits_nothing_new_but_keeps_what_it_has():
    from types import SimpleNamespace

    from vektor.modules.research import family

    def coin(oos, stressed):
        detail = {
            "in_sample": {"net_profit": 5.0},
            "out_of_sample": {"net_profit": oos, "trades": 40, "win_rate": 40.0, "avg_win": 1.0, "avg_loss": -0.5},
            "stress": {"slippage_x2": {"net_profit": stressed}},
        }
        return SimpleNamespace(status="PASS", detail=detail)

    thin = family.stats([coin(8.0, 0.4), coin(6.0, 0.3)])  # 14 unseen, 0.7 left with slippage doubled: 5 %
    assert thin["robust"] and not thin["entry_ok"]
    solid = family.stats([coin(8.0, 5.0), coin(6.0, 2.0)])  # half of the profit survives
    assert solid["robust"] and solid["entry_ok"]
    assert not family.stats([coin(8.0, -0.1), coin(6.0, -0.2)])["entry_ok"]
    # without the margin a PASS is forward-tested; what already trades in Demo is not sent back and forth
    assert selector.decide(facts("none", family_entry=False)) == ("paper", ["forward_test"])
    assert selector.decide(facts("paper", family_entry=False)) == ("paper", [])
    assert selector.decide(facts("paused", family_entry=False)) == ("paper", ["forward_test"])
    assert selector.decide(facts("demo", family_entry=False)) == ("demo", [])


def test_during_a_research_run_only_pauses_are_applied(client):
    demo_owner(client)

    def evaluation(symbol, status, when, oos):
        return StrategyEvaluation(
            run_id=uuid.uuid4(),
            strategy_id="trend_pullback",
            strategy_version="1",
            symbol=symbol,
            params={},
            period_start=when,
            split_at=when,
            period_end=when,
            score=80.0 if status == "PASS" else 10.0,
            status=status,
            oos_trades=40,
            created_at=when,
            detail={
                "in_sample": {"net_profit": 3.0},
                "out_of_sample": {"net_profit": oos, "trades": 40, "win_rate": 40.0, "avg_win": 1.0, "avg_loss": -0.5},
                "stress": {"slippage_x2": {"survives": oos > 0, "net_profit": oos - 1.0}},
            },
        )

    def stage(db, symbol):
        return db.get(StrategyStage, ("trend_pullback", symbol)).stage

    coins = ("BTC/USDT", "ETH/USDT", "XRP/USDT")
    with new_session() as db:
        manage.manage(db, now=T0)
        for symbol in coins:
            db.add(evaluation(symbol, "PASS", T0 + timedelta(hours=1), 8.0))
        db.flush()
        # the run is still going: the numbers may change with the next combination, nothing is admitted yet
        held = manage.manage(db, now=T0 + timedelta(hours=2), frozen=True)
        assert [d for d in held if d.strategy_id == "trend_pullback"] == []
        assert [stage(db, s) for s in coins] == ["none"] * 3
        manage.manage(db, now=T0 + timedelta(hours=3))
        assert [stage(db, s) for s in coins] == ["demo"] * 3
        # a later run rejects one coin: that pause protects money and does not wait for the end of the run
        db.add(evaluation("XRP/USDT", "REJECT", T0 + timedelta(hours=4), -4.0))
        db.flush()
        paused = manage.manage(db, now=T0 + timedelta(hours=5), frozen=True)
        db.commit()
        assert [(d.symbol, d.stage_to, d.reasons) for d in paused if d.strategy_id == "trend_pullback"] == [
            ("XRP/USDT", "paused", ["evaluation_reject"])
        ]


def test_one_lucky_coin_does_not_carry_its_family(client):
    from vektor.modules.research import family

    demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        when = T0 + timedelta(hours=1)
        # the strategy loses on two coins and shines on one: over all coins together it does not earn
        for symbol, status, oos in (
            ("BTC/USDT", "REJECT", -6.0),
            ("ETH/USDT", "REJECT", -5.0),
            ("XRP/USDT", "PASS", 8.0),
        ):
            db.add(
                StrategyEvaluation(
                    run_id=uuid.uuid4(),
                    strategy_id="trend_pullback",
                    strategy_version="1",
                    symbol=symbol,
                    params={},
                    period_start=when,
                    split_at=when,
                    period_end=when,
                    score=80.0 if status == "PASS" else 10.0,
                    status=status,
                    oos_trades=40,
                    created_at=when,
                    detail={
                        "in_sample": {"net_profit": 3.0},
                        "out_of_sample": {
                            "net_profit": oos,
                            "trades": 40,
                            "win_rate": 40.0,
                            "avg_win": 1.0,
                            "avg_loss": -0.5,
                        },
                        "stress": {"slippage_x2": {"survives": oos > 0, "net_profit": oos - 1.0}},
                    },
                )
            )
        db.flush()
        fam = family.families(db)["trend_pullback"]
        assert fam["coins"] == 3 and fam["coins_oos_positive"] == 1 and fam["oos_net"] == -3.0
        assert fam["robust"] is False and fam["significance"] is None  # no stored trades: nothing to resample
        changes = manage.manage(db, now=T0 + timedelta(hours=2))
        db.commit()
        xrp = [d for d in changes if d.symbol == "XRP/USDT"]
        assert [(d.stage_to, d.reasons) for d in xrp] == [("paper", ["forward_test"])]
        assert xrp[0].evidence["family"]["robust"] is False


def test_weekly_resampling_respects_that_trades_of_one_week_move_together():
    from vektor.modules.research import family

    week = family.WEEK
    assert family.weekly_significance([(i * week, 1.0) for i in range(5)]) is None  # too short to judge
    steady = [(i * week, 0.5) for i in range(30)]
    assert family.weekly_significance(steady) == 1.0
    # the same total, but earned in a single week among many slightly losing ones: far from certain
    lumpy = [(i * week, -0.2) for i in range(30)] + [(10 * week + 5, 21.0)]
    assert round(sum(p for _, p in lumpy), 6) == round(sum(p for _, p in steady), 6)
    assert 0.3 < family.weekly_significance(lumpy) < 0.8


def test_the_owner_can_trade_an_unproven_family_in_demo_as_a_forward_test(client, monkeypatch):
    # admitted like a proven family, whatever the verdict of a single coin
    for verdict in ("PASS", "WATCH", "REJECT"):
        assert selector.decide(facts("none", verdict, owner_test=True)) == ("demo", ["owner_forward_test"])
        assert selector.decide(facts("paper", verdict, owner_test=True)) == ("demo", ["owner_forward_test"])
        assert selector.decide(facts("demo", verdict, owner_test=True, owner_entry=True)) == ("demo", [])
    assert selector.decide(facts("none", None, owner_test=True)) == ("none", [])  # never evaluated: no data
    # real damage pauses it like anything else
    hurt = facts("demo", "WATCH", demo=[1.5] + [-1.0] * 6, owner_test=True, owner_entry=True)
    assert selector.decide(hurt) == ("paused", ["demo_losing_streak"])
    # the owner ends the test: what it brought into Demo goes back to Paper, the rest is untouched
    assert selector.decide(facts("demo", "WATCH", owner_entry=True)) == ("paper", ["owner_test_ended"])
    assert selector.decide(facts("demo", "WATCH")) == ("demo", [])

    demo_owner(client)
    with new_session() as db:
        manage.manage(db, now=T0)
        when = T0 + timedelta(hours=1)
        db.add(
            StrategyEvaluation(
                run_id=uuid.uuid4(),
                strategy_id="donchian_slow.short",
                strategy_version="1",
                symbol="XRP/USDT",
                params={},
                period_start=when,
                split_at=when,
                period_end=when,
                score=20.0,
                status="REJECT",
                oos_trades=3,
                created_at=when,
                detail={"in_sample": {"net_profit": -1.0}, "out_of_sample": {"net_profit": 2.0, "trades": 3}},
            )
        )
        db.flush()

        def moves(changes):
            return [(d.symbol, d.stage_to, d.reasons) for d in changes if d.strategy_id == "donchian_slow.short"]

        assert moves(manage.manage(db, now=T0 + timedelta(hours=2))) == []
        monkeypatch.setattr(manage, "owner_families", lambda: frozenset({"donchian_slow.short"}))
        assert moves(manage.manage(db, now=T0 + timedelta(hours=3))) == [("XRP/USDT", "demo", ["owner_forward_test"])]
        assert moves(manage.manage(db, now=T0 + timedelta(hours=4))) == []
        monkeypatch.setattr(manage, "owner_families", lambda: frozenset())
        # this coin's own verdict is REJECT: without the owner's test it does not just leave Demo, it is paused
        assert moves(manage.manage(db, now=T0 + timedelta(hours=5))) == [("XRP/USDT", "paused", ["evaluation_reject"])]
        db.commit()


def test_forward_families_are_read_from_the_setting():
    from vektor.core.config import Settings

    assert Settings(demo_forward_families="").forward_families == frozenset()
    got = Settings(demo_forward_families=" donchian_slow.short, breakout ").forward_families
    assert got == {"donchian_slow.short", "breakout"}


def test_a_proven_family_trades_on_every_evaluated_coin():
    # no coin has to pass alone: slow strategies never collect enough trades per coin
    for verdict in ("PASS", "WATCH", "REJECT"):
        assert selector.decide(facts("none", verdict, family_proven=True)) == ("demo", ["family_proven"])
        assert selector.decide(facts("paper", verdict, family_proven=True)) == ("demo", ["family_proven"])
        assert selector.decide(facts("demo", verdict, family_proven=True)) == ("demo", [])
    assert selector.decide(facts("none", None, family_proven=True)) == ("none", [])  # never evaluated: no data
    # real damage in its own trades still pauses it, and it returns only after a new evaluation
    assert selector.decide(facts("demo", "REJECT", demo=[1.5] + [-1.0] * 6, family_proven=True)) == (
        "paused",
        ["demo_losing_streak"],
    )
    assert selector.decide(facts("paused", "REJECT", family_proven=True)) == ("demo", ["family_proven"])
    stale = facts("paused", "REJECT", family_proven=True, evaluated_at=T0 - timedelta(days=1))
    assert selector.decide(stale) == ("paused", [])


def test_a_family_is_proven_only_when_both_periods_carry_it():
    from types import SimpleNamespace

    from vektor.modules.research import family

    week = family.WEEK

    def coin(is_pnl, oos_pnl, weeks=40):
        # a list gives the in-sample weeks one by one (to make a period that wins and loses in turn)
        seq = is_pnl if isinstance(is_pnl, list) else [is_pnl] * weeks
        is_pnl = sum(seq) / weeks
        trades = {
            "in_sample": [[i * week, v] for i, v in enumerate(seq)],
            "out_of_sample": [[(weeks + i) * week, oos_pnl] for i in range(weeks)],
        }
        half = {"trades": weeks, "win_rate": 100.0 if oos_pnl > 0 else 0.0, "avg_win": abs(oos_pnl), "avg_loss": None}
        return SimpleNamespace(
            status="WATCH",
            detail={
                "in_sample": {"net_profit": is_pnl * weeks, "trades": weeks},
                "out_of_sample": {"net_profit": oos_pnl * weeks, **half},
                "stress": {"slippage_x2": {"net_profit": (oos_pnl - 0.01) * weeks}},
                "trades": trades,
            },
        )

    both = family.stats([coin(0.3, 0.3), coin(0.2, 0.4)])
    assert both["robust"] and both["proven"] and both["significance"] == 1.0
    # all of the profit comes from the unseen period: robust by the sums, but not proven
    choppy = [1.0, -1.0] * 19 + [1.0, -0.9]  # in-sample: up and down, a hair above zero in the end
    one_sided = family.stats([coin(choppy, 0.5), coin(choppy, 0.5)])
    assert 0.3 < one_sided["in_sample_significance"] < 0.8 and one_sided["significance"] == 1.0
    assert one_sided["robust"] and not one_sided["proven"]
    few = family.stats([coin(0.3, 0.3, weeks=20)])
    assert few["robust"] and not few["proven"]  # fewer than 50 unseen trades


def test_donchian_slow_is_the_trend_rule_on_the_scale_of_days():
    from vektor.modules.strategy import donchian_slow, donchian_trend, registry

    p = donchian_slow.Params()
    assert (p.entry_bars, p.exit_bars, p.stop_atr) == (120, 60, 5.0)
    assert isinstance(p, donchian_trend.Params) and p.fee_rate == donchian_trend.Params().fee_rate
    assert registry.get("donchian_slow") is donchian_slow and registry.get("donchian_slow.short") is donchian_slow
    assert "donchian_slow.short" in registry.research_ids()
