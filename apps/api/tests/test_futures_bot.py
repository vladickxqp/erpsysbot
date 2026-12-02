from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from tests.test_bot import NOW, add_signal, quote, running_bot, setup_market, user  # noqa: F401 - fixture
from tests.test_demo_trading import FakeExchange, demo  # noqa: F401 - fixture
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import PaperAccount, Position
from vektor.modules.execution.bybit import Fill


def test_paper_futures_long_locks_only_the_margin_and_books_the_result(user):  # noqa: F811
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        bot.market = "perp"
        bot.risk = {**bot.risk, "max_leverage": 10}
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.market == "perp" and pos.side == "long" and 1 < pos.leverage <= 10
        assert pos.margin == pytest.approx(pos.qty * pos.entry_price / pos.leverage, rel=1e-6)
        assert pos.liquidation < pos.stop < pos.entry_price  # liquidation lies beyond the stop
        assert account.cash == pytest.approx(D("100") - pos.margin - pos.entry_fee)
        assert pos.initial_risk <= D("0.5") + D("0.01")  # leverage did not raise the risk
        service.close_position(db, pos, D("61000"), "take_profit", NOW)
        expected = pos.qty * (D("61000") - pos.entry_price) - pos.entry_fee - pos.exit_fee
        assert pos.pnl == pytest.approx(expected)
        assert account.cash == pytest.approx(D("100") + pos.pnl)


def test_paper_short_profits_when_the_price_falls(user):  # noqa: F811
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        bot.strategies = [*bot.strategies, "trend_pullback.short"]
        sig = add_signal(
            db,
            created=NOW - timedelta(minutes=5),
            entry="60000",
            stop="61200",
            take="57600",
            strategy="trend_pullback.short",
        )
        sig.direction = "short"
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.side == "short" and pos.market == "perp" and pos.take < pos.entry_price < pos.stop
        service.close_position(db, pos, D("58000"), "take_profit", NOW)
        assert pos.pnl > 0 and account.cash == pytest.approx(D("100") + pos.pnl)


def test_demo_futures_check_trade_goes_through_the_futures_executor(demo, monkeypatch):  # noqa: F811
    fake, owner = demo
    perp = FakeExchange()
    perp.balance = D("1000")
    made = []

    def factory(base, side, leverage=1):
        made.append((side, leverage))
        return perp

    monkeypatch.setattr(service, "perp_executor_for", factory)
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        bot.risk = {**bot.risk, "max_leverage": 25}
        db.commit()
        pos = service.test_trade(db, bot, quote(), now=NOW, market_kind="perp", side="short")
        db.commit()
        assert pos.side == "short" and pos.market == "perp" and pos.status == "open"
        assert made[0][0] == "short" and made[0][1] == pos.leverage and pos.leverage > 1
        assert [c[0] for c in perp.calls] == ["buy", "stop"] and fake.calls == []  # spot untouched
        assert perp.calls[1][3] == pos.stop > pos.entry_price  # the short's stop rests above the entry
        account = db.scalars(select(PaperAccount)).one()
        assert account.cash == pytest.approx(D("100") - pos.margin - pos.entry_fee)
        bot.status = "STOPPED"  # only the open position is managed on the next tick
        db.commit()
        pid = pos.id
    perp.filled["S1"] = Fill("S1", pos.qty, pos.stop, pos.qty * pos.stop * D("0.00055"))
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=5))
        db.commit()
        pos = db.get(Position, pid)
        assert pos.status == "closed" and pos.exit_reason == "stop_loss" and pos.pnl < 0


def test_check_trades_do_not_count_towards_the_losing_streak(user):  # noqa: F811
    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        db.commit()
        for i in range(3):
            pos = service.test_trade(db, bot, quote(), now=NOW + timedelta(hours=i), market_kind="perp")
            service.close_position(db, pos, pos.entry_price, "test_done", NOW + timedelta(hours=i, minutes=15))
            db.commit()
        assert account.consecutive_losses == 0 and account.last_loss_at is None
        assert service.test_trade(db, bot, quote(), now=NOW + timedelta(hours=4)) is not None


def test_funding_is_part_of_a_futures_result(user):  # noqa: F811
    from vektor.modules.marketdata.models import Candle, DerivativesMetric

    with new_session() as db:
        setup_market(db)
        bot, account = running_bot(db, user)
        bot.market = "perp"
        add_signal(db, created=NOW - timedelta(minutes=5))
        db.commit()
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        pos = db.scalars(select(Position)).one()
        at = (NOW + timedelta(hours=8)).replace(hour=16, minute=0, second=0, microsecond=0)
        db.add(DerivativesMetric(exchange="bybit", symbol="BTC/USDT", metric="funding", ts=at, value=D("0.0001")))
        for i in range(-2, 3):
            t = at + timedelta(minutes=15 * i)
            db.add(
                Candle(
                    exchange="bybit",
                    symbol="BTC/USDT",
                    timeframe="15m",
                    ts=t,
                    open=D("60100"),
                    high=D("60200"),
                    low=D("60000"),
                    close=D("60100"),
                    volume=D("1"),
                )
            )
        db.commit()
        service.manage(db, pos, at + timedelta(hours=1))
        assert pos.funding == pytest.approx(pos.qty * D("60100") * D("0.0001"))  # a long pays
        service.close_position(db, pos, D("60100"), "take_profit", at + timedelta(hours=1))
        move = pos.qty * (D("60100") - pos.entry_price)
        assert pos.pnl == pytest.approx(move - pos.entry_fee - pos.exit_fee - pos.funding)
        assert account.cash == pytest.approx(D("100") + pos.pnl)


def test_risk_base_moves_in_steps():
    from vektor.modules.bot.models import PaperAccount

    a = PaperAccount(initial_balance=D("100"), cash=D("100"), peak_equity=D("100"), day_start_equity=D("100"))
    assert service.step_risk_base(a, D("100"), NOW) and a.risk_base == D("100")
    assert not service.step_risk_base(a, D("103"), NOW + timedelta(days=1))  # a small swing keeps the base
    assert service.step_risk_base(a, D("106"), NOW + timedelta(days=2)) and a.risk_base == D("106")  # 5 % step
    assert service.step_risk_base(a, D("107"), NOW + timedelta(days=9)) and a.risk_base == D("107")  # weekly


def test_unknown_exchange_position_blocks_that_coin(demo, monkeypatch):  # noqa: F811
    fake, owner = demo

    class Ccxt:
        def fetch_positions(self, symbols):
            return [{"symbol": "BTC/USDT:USDT", "side": "long", "contracts": 0.5}]

    fake.ex = Ccxt()
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        assert db.scalars(select(Position)).all() == []  # the signal on BTC was not taken
        from vektor.modules.bot.models import BotEvent

        msgs = [e.message for e in db.scalars(select(BotEvent))]
        assert any("does not know" in m for m in msgs)
        assert any("unknown_exchange_position" in m for m in msgs)
