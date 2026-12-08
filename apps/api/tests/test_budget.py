from decimal import Decimal

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.bot.models import Bot, PaperAccount


def test_budget_moves_every_reference_level_by_the_same_amount(client):
    register(client)
    client.get("/api/bot")  # creates bot and ledger (100)
    with new_session() as db:
        acc = db.scalars(select(PaperAccount)).one()
        acc.cash, acc.peak_equity, acc.day_start_equity = Decimal("98"), Decimal("101"), Decimal("99")
        bot = db.scalars(select(Bot)).one()
        bot.risk = {**bot.risk, "capital_floor_base": "100"}
        db.commit()
    r = client.put("/api/bot/budget", json={"amount": 3000})
    assert r.status_code == 200, r.text
    assert r.json()["budget"].startswith("3000")
    with new_session() as db:
        acc = db.scalars(select(PaperAccount)).one()
        bot = db.scalars(select(Bot)).one()
        assert acc.initial_balance == Decimal("3000")
        assert acc.cash == Decimal("2998")  # the 2 USDT loss stays a loss
        assert acc.peak_equity == Decimal("3001")
        assert acc.day_start_equity == Decimal("2999")
        assert Decimal(bot.risk["capital_floor_base"]) == Decimal("3000")


def test_budget_out_of_range_is_refused(client):
    register(client)
    client.get("/api/bot")
    assert client.put("/api/bot/budget", json={"amount": 10}).status_code == 422
    assert client.put("/api/bot/budget", json={"amount": 1_000_000}).status_code == 422
