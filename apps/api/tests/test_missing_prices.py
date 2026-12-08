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


def test_one_coin_without_price_is_still_an_error(client):
    register(client)
    client.post("/api/bot/start")
    with new_session() as db:
        bot = db.scalars(select(Bot)).one()
        service._missing_prices(db, bot, ["NEAR/USDT"], all_gone=False, now=datetime.now(UTC))
        db.flush()
        rows = _events(db, bot.owner_id)
        assert [(e.kind, e.message) for e in rows] == [("error", "no live price for NEAR/USDT")]
