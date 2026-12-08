from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from tests.test_bot import NOW, quote
from tests.test_demo_trading import FakeExchange, demo  # noqa: F401 - fixture
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import BotEvent, Position
from vektor.modules.execution.bybit import Fill


class FakePerp(FakeExchange):
    """A futures account: the target can rest as a reduce-only limit and fill in parts."""

    def __init__(self):
        super().__init__()
        self.balance = D("1000")
        self.partial = {}
        self.fail_take = False

    def place_take(self, symbol, qty, price):
        self.calls.append(("take", symbol, qty, price))
        if self.fail_take:
            raise RuntimeError("take refused")
        return "T1"

    def partial_fill(self, symbol, order_id):
        return self.partial.get(order_id) or self.filled.get(order_id)


@pytest.fixture
def perp(demo, monkeypatch):  # noqa: F811
    fake, owner = demo
    ex = FakePerp()
    monkeypatch.setattr(service, "perp_executor_for", lambda base, side, leverage=1: ex)
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        bot.risk = {**bot.risk, "max_leverage": 10}
        db.commit()
        pos = service.test_trade(db, bot, quote(), now=NOW, market_kind="perp", side="long")
        bot.status = "STOPPED"  # only the open position is managed on the next tick
        db.commit()
        return ex, owner, pos.id


def _tick(owner, minutes):
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=minutes))
        db.commit()


def test_futures_entry_rests_stop_and_target(perp):
    ex, owner, pid = perp
    assert [c[0] for c in ex.calls] == ["buy", "stop", "take"]
    with new_session() as db:
        pos = db.get(Position, pid)
        assert pos.stop_order_id == "S1" and pos.take_order_id == "T1"
        assert ex.calls[2][2] == pos.qty and ex.calls[2][3] == pos.take


def test_target_filled_while_asleep_is_booked_and_the_stop_cancelled(perp):
    ex, owner, pid = perp
    with new_session() as db:
        pos = db.get(Position, pid)
        qty, take = pos.qty, pos.take
    ex.filled["T1"] = Fill("T1", qty, take, qty * take * D("0.0002"))
    _tick(owner, 30)
    with new_session() as db:
        pos = db.get(Position, pid)
        assert pos.status == "closed" and pos.exit_reason == "take_profit" and pos.exit_price == take
        assert pos.pnl > 0
    assert ("cancel", "S1") in ex.calls


def test_part_of_the_target_filled_before_the_stop_is_counted(perp):
    ex, owner, pid = perp
    with new_session() as db:
        pos = db.get(Position, pid)
        qty, take, stop = pos.qty, pos.take, pos.stop
    half = qty / 2
    ex.partial["T1"] = Fill("T1", half, take, half * take * D("0.0002"))
    ex.filled["S1"] = Fill("S1", qty - half, stop, (qty - half) * stop * D("0.00055"))
    _tick(owner, 30)
    with new_session() as db:
        pos = db.get(Position, pid)
        assert pos.status == "closed" and pos.exit_reason == "stop_loss"
        assert pos.exit_price == pytest.approx((half * take + (qty - half) * stop) / qty)
        assert pos.exit_fee == pytest.approx(half * take * D("0.0002") + (qty - half) * stop * D("0.00055"))


def test_refused_target_leaves_the_stop_and_warns(demo, monkeypatch):  # noqa: F811
    fake, owner = demo
    ex = FakePerp()
    ex.fail_take = True
    monkeypatch.setattr(service, "perp_executor_for", lambda base, side, leverage=1: ex)
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        pos = service.test_trade(db, bot, quote(), now=NOW, market_kind="perp", side="long")
        db.commit()
        assert pos.status == "open" and pos.stop_order_id == "S1" and pos.take_order_id is None
        warned = db.scalars(select(BotEvent).where(BotEvent.kind == "warning")).all()
        assert any("target order refused" in e.message for e in warned)
