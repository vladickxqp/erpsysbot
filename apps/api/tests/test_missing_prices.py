from datetime import UTC, datetime

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import Bot, BotEvent


def _events(db, owner_id):
    return db.scalars(
        select(BotEvent).where(BotEvent.owner_id == owner_id, BotEvent.kind.in_(("warning", "error")))
    ).all()


def test_no_price_at_all_is_one_warning_not_an_error_per_coin(client):
    register(client)
    client.post("/api/bot/start")
    with new_session() as db:
        bot = db.scalars(select(Bot)).one()
        now = datetime.now(UTC)
        for _ in range(3):  # three ticks right after the computer woke up
            service._missing_prices(db, bot, ["BTC/USDT", "ETH/USDT"], all_gone=True, now=now)
            db.flush()
        rows = _events(db, bot.owner_id)
        assert [(e.kind, e.message) for e in rows] == [("warning", "no live prices, network not reachable")]


def test_one_coin_without_price_is_an_error_only_when_it_lasts(client):
    register(client)
    client.post("/api/bot/start")
    service._price_misses.clear()
    with new_session() as db:
        bot = db.scalars(select(Bot)).one()
        now = datetime.now(UTC)
        for _ in range(service.PRICE_MISS_TICKS - 1):  # a lost request or two: nothing is reported
            service._missing_prices(db, bot, ["NEAR/USDT"], all_gone=False, now=now)
            db.flush()
        assert _events(db, bot.owner_id) == []
        service._missing_prices(db, bot, ["NEAR/USDT"], all_gone=False, now=now)
        db.flush()
        rows = _events(db, bot.owner_id)
        assert [(e.kind, e.message) for e in rows] == [("error", "no live price for NEAR/USDT")]


def test_a_price_that_comes_back_resets_the_count(client):
    register(client)
    client.post("/api/bot/start")
    service._price_misses.clear()
    calls = {"n": 0}

    def flaky(symbol):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("slow")
        return {"last": 100, "bid": 99.9, "ask": 100.1, "quote_volume": 10_000_000}

    with new_session() as db:
        bot = db.scalars(select(Bot)).one()
        bot.symbols, bot.strategies = ["BTC/USDT"], ["donchian_trend"]
        service._price_misses[(bot.id, "BTC/USDT")] = 2
        service.tick(db, bot, flaky, now=datetime.now(UTC))
        assert calls["n"] == 2  # retried at once
        assert (bot.id, "BTC/USDT") not in service._price_misses
        assert _events(db, bot.owner_id) == []
