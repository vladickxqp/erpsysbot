from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from tests.conftest import register
from tests.test_email_codes import _code, mail  # noqa: F401 - fixture
from vektor.core.db import new_session
from vektor.modules.bot import service
from vektor.modules.bot.models import Bot, PaperAccount
from vektor.modules.identity.models import User, UserConsent
from vektor.modules.research.models import StrategyStage

NOW = datetime(2026, 12, 28, tzinfo=UTC)


def _bot(db, email):
    uid = db.scalar(select(User.id).where(User.email == email))
    return (
        db.scalar(select(Bot).where(Bot.owner_id == uid)),
        db.scalar(select(PaperAccount).where(PaperAccount.owner_id == uid)),
    )


def test_a_new_account_trades_on_paper_at_once_and_the_admin_does_not(client):
    register(client)
    with new_session() as db:
        assert _bot(db, "eva@example.org") == (None, None)
        admin = db.scalar(select(User.id))
        bot, _ = service.get_or_create(db, admin)
        bot.risk = {**bot.risk, "max_open_positions": 4, "capital_floor_base": "777"}
        for sid, symbol, stage in (
            ("donchian_slow", "BTC/USDT", "demo"),
            ("donchian_slow", "ETH/USDT", "paper"),
            ("donchian_slow", "SOL/USDT", "none"),
        ):
            db.add(StrategyStage(strategy_id=sid, symbol=symbol, stage=stage, since=NOW, evidence={}))
        db.commit()
    register(client, email="max@example.org", name="Max")
    with new_session() as db:
        bot, account = _bot(db, "max@example.org")
        assert (bot.mode, bot.status, bot.auto_manage) == ("paper", "RUNNING", True)
        assert bot.combos == ["donchian_slow|BTC/USDT", "donchian_slow|ETH/USDT"]
        assert bot.risk["max_open_positions"] == 4 and "capital_floor_base" not in bot.risk
        assert account.initial_balance == account.cash == account.peak_equity == Decimal("3000")
        uid = bot.owner_id
        kinds = set(db.scalars(select(UserConsent.kind).where(UserConsent.user_id == uid)))
        assert kinds == {"terms", "privacy", "age", "cookies"}
        assert _bot(db, "eva@example.org")[0].status == "STOPPED"


def test_with_mail_codes_the_bot_starts_only_after_the_address_is_confirmed(client, mail):  # noqa: F811
    r = register(client)
    client.post("/api/auth/verify", json={"challenge": r.json()["challenge"], "code": _code(mail)})
    client.post("/api/auth/logout")
    r = register(client, email="max@example.org", name="Max")
    with new_session() as db:
        assert _bot(db, "max@example.org") == (None, None)
    ok = client.post("/api/auth/verify", json={"challenge": r.json()["challenge"], "code": _code(mail)})
    assert ok.status_code == 200
    with new_session() as db:
        assert _bot(db, "max@example.org")[0].status == "RUNNING"


def test_a_stopped_bot_stays_stopped_at_the_next_sign_in(client):
    register(client)
    register(client, email="max@example.org", name="Max")
    assert client.post("/api/bot/stop").status_code == 200
    with new_session() as db:
        bot, _ = _bot(db, "max@example.org")
        service.start_for_new_account(db, bot.owner_id)
        assert bot.status == "STOPPED"


def test_prices_are_asked_once_for_all_bots():
    asked = []

    def quote(symbol):
        asked.append(symbol)
        if symbol == "BAD/USDT":
            raise TimeoutError
        return {"last": 1}

    get = service.shared_quotes(quote)
    for _ in range(50):
        assert get("BTC/USDT") == {"last": 1}
        with pytest.raises(TimeoutError):
            get("BAD/USDT")
    assert asked.count("BTC/USDT") == 1 and asked.count("BAD/USDT") == 2
