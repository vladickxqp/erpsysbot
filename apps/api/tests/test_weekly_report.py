from decimal import Decimal

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.notify import texts


def test_week_summary_and_message(client):
    register(client)
    client.get("/api/bot")
    with new_session() as db:
        from sqlalchemy import select

        from vektor.modules.bot.models import Bot

        bot = db.scalars(select(Bot)).one()
        w = service.week_summary(db, bot)
        assert w["trades"] == 0 and w["pnl"] == Decimal(0) and w["changes"] == []
        for loc in ("de", "en", "ru"):
            msg = texts.weekly_msg(loc, {**w, "uptime": 40.0})
            assert texts.WEEK_TEXT[loc]["title"] in msg and "40 %" in msg
            assert texts.WEEK_TEXT[loc]["low"] in msg
