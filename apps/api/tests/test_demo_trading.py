from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from tests.conftest import register
from tests.test_bot import NOW, add_signal, candle, quote, running_bot, setup_market
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import BotEvent, PaperAccount, Position
from vektor.modules.exchange.models import ExchangeCredential
from vektor.modules.execution.bybit import BybitExecutor, Fill
from vektor.modules.identity.models import User
from vektor.modules.signals.models import TradingSignal


class FakeExchange:
    """Stands in for BybitExecutor: records calls, returns fills like the exchange would."""

    def __init__(self):
        self.calls = []
        self.fail_buy = self.fail_stop = False
        self.filled = {}  # resting order id -> Fill once the exchange executed it
        self.found = None  # what a lookup by client id returns after a failed buy
        self.sell_price = D("62600")
        self.resting = 0
        self.states = {}
        self.balance = D("50000")

    def buy(self, symbol, qty, client_id):
        self.calls.append(("buy", symbol, qty, client_id))
        if self.fail_buy:
            raise RuntimeError("insufficient balance")
        base_fee = qty * D("0.001")  # Bybit charges spot buy fees in the base coin
        return Fill("B1", qty - base_fee, D("60010"), base_fee * D("60010"))

    def place_stop(self, symbol, qty, trigger):
        self.calls.append(("stop", symbol, qty, trigger))
        if self.fail_stop:
            raise RuntimeError("stop refused")
        self.resting += 1
        return {1: "S1", 2: "T1"}.get(self.resting, f"R{self.resting}")

    def stop_fill(self, symbol, order_id):
        self.calls.append(("stop_fill", order_id))
        return self.filled.get(order_id)

    def order_state(self, symbol, order_id):
        self.calls.append(("state", order_id))
        return self.states.get(order_id, "open")

    def free(self, asset):
        return self.balance

    def find(self, symbol, client_id):
        self.calls.append(("find", client_id))
        return self.found

    def cancel_stop(self, symbol, order_id):
        self.calls.append(("cancel", order_id))

    def sell(self, symbol, qty, client_id):
        self.calls.append(("sell", symbol, qty, client_id))
        return Fill("X1", qty, self.sell_price, qty * self.sell_price * D("0.001"))


@pytest.fixture
def demo(client, monkeypatch):
    fake = FakeExchange()
    monkeypatch.setattr(service, "executor_for", lambda db, bot: fake if bot.mode == "demo" else None)
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        setup_market(db)
        bot, _ = running_bot(db, owner)
        bot.mode = "demo"
        add_signal(db)
        db.commit()
    return fake, owner


def open_one(owner):
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW)
        db.commit()


def test_entry_buys_on_exchange_and_rests_stop_and_target(demo):
    fake, owner = demo
    open_one(owner)
    kinds = [c[0] for c in fake.calls]
    assert kinds == ["buy", "stop", "stop"]
    with new_session() as db:
        pos = db.scalars(select(Position)).one()
        assert pos.mode == "demo" and pos.status == "open" and pos.entry_order_id == "B1"
        assert pos.stop_order_id == "S1" and pos.take_order_id == "T1"
        assert fake.calls[2][3] == pos.take == D("62500")
        assert fake.calls[1][2] == pos.qty  # the stop covers exactly what was received after fees
        assert fake.calls[1][3] == pos.stop == D("58800")
        assert fake.calls[0][3] == pos.client_order_id  # idempotency key sent to the exchange
        account = db.scalars(select(PaperAccount)).one()
        assert account.cash == D("100") - pos.qty * pos.entry_price - pos.entry_fee
        # the budget is the bot's own ledger, far below the demo account's balance
        assert pos.qty * pos.entry_price < D("100")


def test_stop_filled_on_exchange_closes_the_position(demo):
    fake, owner = demo
    open_one(owner)
    with new_session() as db:
        qty = db.scalars(select(Position)).one().qty
    fake.filled["S1"] = Fill("S1", qty, D("58790"), qty * D("58790") * D("0.001"))
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=20))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "stop_loss" and pos.exit_price == D("58790")
        assert pos.exit_order_id == "S1" and pos.pnl < 0
    assert ("sell", "BTC/USDT") not in [c[:2] for c in fake.calls]
    assert ("cancel", "T1") in fake.calls  # the target order no longer has anything to sell


def test_target_filled_on_exchange_while_the_bot_slept(demo):
    fake, owner = demo
    open_one(owner)
    with new_session() as db:
        qty = db.scalars(select(Position)).one().qty
    fake.filled["T1"] = Fill("T1", qty, D("62510"), qty * D("62510") * D("0.001"))
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(hours=6))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.exit_reason == "take_profit" and pos.exit_price == D("62510") and pos.pnl > 0
    assert ("cancel", "S1") in fake.calls


def test_buy_error_but_filled_is_kept(demo):
    fake, owner = demo
    fake.fail_buy = True
    fake.found = Fill("B9", D("0.0004"), D("60020"), D("0.024"))
    open_one(owner)
    with new_session() as db:
        pos = db.scalars(select(Position)).one()
        assert pos.status == "open" and pos.entry_order_id == "B9" and pos.stop_order_id == "S1"


def test_unconfirmed_buy_is_reconciled_on_the_next_tick(demo):
    fake, owner = demo
    fake.fail_buy = True
    fake.found = "pending"
    open_one(owner)
    with new_session() as db:
        pos = db.scalars(select(Position)).one()
        assert pos.status == "opening"
        assert db.scalars(select(PaperAccount)).one().cash == D("100")
    fake.found = Fill("B7", D("0.0004"), D("60020"), D("0.024"))
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=15))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "open" and pos.entry_order_id == "B7" and pos.stop_order_id == "S1"
        assert db.scalars(select(PaperAccount)).one().cash == D("100") - D("0.0004") * D("60020") - D("0.024")


def test_entry_never_seen_by_the_exchange_is_dropped(demo):
    fake, owner = demo
    fake.fail_buy = True
    fake.found = "pending"
    open_one(owner)
    fake.found = None
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=15))
        db.commit()
        assert db.scalars(select(Position)).first() is None


def test_target_cancels_the_stop_then_sells(demo):
    fake, owner = demo
    open_one(owner)
    with new_session() as db:
        candle(db, NOW, 59900, 62700)
        db.commit()
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=20))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "take_profit"
        assert pos.exit_price == D("62600") and pos.exit_order_id == "X1" and pos.pnl > 0
        assert pos.exit_fee == pos.qty * D("62600") * D("0.001")
    kinds = [c[0] for c in fake.calls]
    assert kinds.index("cancel") < kinds.index("sell")


def test_refused_stop_means_immediate_exit(demo):
    fake, owner = demo
    fake.fail_stop = True
    open_one(owner)
    with new_session() as db:
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "stop_order_failed"
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("%stop order refused%")))


def test_failed_buy_opens_nothing(demo):
    fake, owner = demo
    fake.fail_buy = True
    open_one(owner)
    with new_session() as db:
        assert db.scalars(select(Position)).first() is None
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("%buy failed%")))
        assert db.scalars(select(PaperAccount)).one().cash == D("100")
    assert ("find", fake.calls[0][3]) in fake.calls  # asked the exchange before giving up


def test_emergency_stop_exits_on_exchange(demo):
    fake, owner = demo
    open_one(owner)
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.set_status(db, bot, "emergency_stop")
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "emergency_exit"
    assert [c[0] for c in fake.calls][-2:] == ["stop_fill", "sell"]


def test_mode_switch_rules(client):
    register(client)
    r = client.put("/api/bot", json={"mode": "demo"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "demo_key_missing"
    r = client.put("/api/bot", json={"mode": "live"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "live_not_available"
    uid = client.get("/api/me").json()["id"]
    with new_session() as db:
        db.add(
            ExchangeCredential(
                owner_id=db.get(User, uid).id, environment="demo", exchange="bybit", sealed=b"x" * 40, key_hint="…abcd"
            )
        )
        db.commit()
    r = client.put("/api/bot", json={"mode": "demo"})
    assert r.status_code == 200 and r.json()["mode"] == "demo"
    assert client.put("/api/bot", json={"mode": "paper"}).json()["mode"] == "paper"


class FakeCcxt:
    """Minimal ccxt surface for BybitExecutor: checks the exact requests and fee handling."""

    def __init__(self):
        self.created = []

    def load_markets(self):
        return {}

    def market(self, symbol):
        return {"precision": {"amount": 0.0001, "price": 0.01}}

    def price_to_precision(self, symbol, price):
        return f"{price:.2f}"

    def create_order(self, symbol, type_, side, amount, price, params):
        self.created.append((symbol, type_, side, amount, params))
        return {"id": f"O{len(self.created)}"}

    def fetch_order(self, order_id, symbol, params):
        side = self.created[int(order_id[1:]) - 1][2]
        amount = self.created[int(order_id[1:]) - 1][3]
        fee = {"cost": amount * 0.001, "currency": "SOL"} if side == "buy" else {"cost": 0.0141, "currency": "USDT"}
        return {"id": order_id, "status": "closed", "filled": amount, "average": 70.5, "fees": [fee]}

    def fetch_balance(self):
        return {"free": {"SOL": 0.19975}}

    def fetch_open_orders(self, symbol, since, limit, params):
        if params.get("orderLinkId") == "known":
            return [
                {
                    "id": "O9",
                    "clientOrderId": "known",
                    "status": "closed",
                    "side": "buy",
                    "filled": 0.2,
                    "average": 70.0,
                    "fees": [{"cost": 0.0002, "currency": "SOL"}],
                }
            ]
        return []

    def fetch_closed_orders(self, symbol, since, limit, params):
        return []


def test_bybit_executor_requests_and_fees():
    ccxt_fake = FakeCcxt()
    ex = BybitExecutor(ccxt_fake, wait_seconds=0)
    fill = ex.buy("SOL/USDT", D("0.20004"), "abc")
    assert ccxt_fake.created[0] == ("SOL/USDT", "market", "buy", 0.2, {"marketUnit": "baseCoin", "orderLinkId": "abc"})
    assert fill.qty == D("0.2") - D(str(0.2 * 0.001)) and fill.fee == D(str(0.2 * 0.001)) * D("70.5")
    stop_id = ex.place_stop("SOL/USDT", fill.qty, D("65.123"))
    assert ccxt_fake.created[1][4] == {"triggerPrice": "65.12", "orderFilter": "StopOrder"} and stop_id == "O2"
    sold = ex.sell("SOL/USDT", D("0.2"), "abc-x")
    assert ccxt_fake.created[2][3] == 0.1997  # never more than the free balance, rounded down to the step
    assert sold.fee == D("0.0141")


def test_bybit_executor_finds_orders_by_client_id():
    ex = BybitExecutor(FakeCcxt(), wait_seconds=0)
    found = ex.find("SOL/USDT", "known")
    assert found.order_id == "O9" and found.qty == D("0.2") - D("0.0002")
    assert ex.find("SOL/USDT", "unknown") is None


def test_missing_stop_is_placed_again(demo):
    fake, owner = demo
    open_one(owner)
    fake.states["S1"] = "gone"  # cancelled by hand on the exchange
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=15))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "open" and pos.stop_order_id == "R3"
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("%placed again%")))


def test_missing_stop_that_cannot_be_replaced_closes_the_position(demo):
    fake, owner = demo
    open_one(owner)
    fake.states["S1"] = "gone"
    fake.fail_stop = True
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=15))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "stop_order_failed"


def test_low_exchange_balance_blocks_the_buy(demo):
    fake, owner = demo
    fake.balance = D("1")
    open_one(owner)
    with new_session() as db:
        assert db.scalars(select(Position)).first() is None
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("%balance too low%")))
    assert "buy" not in [c[0] for c in fake.calls]


def test_old_signal_is_not_traded(client):
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        setup_market(db)
        running_bot(db, owner)
        add_signal(db, created=NOW - timedelta(hours=3))
        db.commit()
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        bot.last_tick_at = NOW - timedelta(days=3)  # restarted after a long pause
        sig = db.scalars(select(TradingSignal)).one()
        sig.created_at = NOW - timedelta(minutes=30)
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        assert db.scalars(select(Position)).first() is None
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("%signal too old%")))


def test_capital_floor_closes_everything_and_stops(client):
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        setup_market(db)
        bot, account = running_bot(db, owner)
        account.cash = D("79")  # below 80 % of the 100 start
        db.commit()
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW)
        db.commit()
        assert bot.status == "STOPPED" and bot.status_reason == "capital floor reached"
        assert db.scalar(select(BotEvent.id).where(BotEvent.message.like("capital floor reached%")))


def test_paused_bot_still_protects_its_open_position(client):
    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        setup_market(db)
        running_bot(db, owner)
        add_signal(db)
        db.commit()
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW)
        service.set_status(db, bot, "pause")
        candle(db, NOW, 58500, 60100)
        db.commit()
    with new_session() as db:
        bot, _ = service.get_or_create(db, owner)
        service.tick(db, bot, quote(), now=NOW + timedelta(minutes=20))
        db.commit()
        pos = db.scalars(select(Position)).one()
        assert pos.status == "closed" and pos.exit_reason == "stop_loss"


def test_repeated_error_is_sent_once_an_hour(client):
    from vektor.modules.notify.models import Notification

    uid = register(client).json()["id"]
    with new_session() as db:
        owner = db.get(User, uid).id
        for _ in range(3):
            service.event(db, owner, "error", "no live price for SOL/USDT")
            db.flush()
        db.commit()
        assert len(db.scalars(select(Notification).where(Notification.kind == "error")).all()) == 1
        assert len(db.scalars(select(BotEvent).where(BotEvent.kind == "error")).all()) == 3
