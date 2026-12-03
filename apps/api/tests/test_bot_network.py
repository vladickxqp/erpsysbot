from datetime import UTC, datetime, timedelta

import ccxt
from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session
from vektor.jobs.models import Job
from vektor.modules.bot import service
from vektor.modules.bot.models import Bot, BotEvent


def _run(monkeypatch, exc):
    def broken(db, bot, *a, **k):
        raise exc

    monkeypatch.setattr(service, "tick", broken)
    with new_session() as db:
        service.tick_job(db, Job(kind="bot.tick", payload={}))
        db.commit()
        return db.scalars(select(Bot)).one()


def test_a_clock_or_network_problem_does_not_stop_the_bot(client, monkeypatch):
    register(client)
    assert client.post("/api/bot/start").json()["status"] == "RUNNING"
    service._network_since.clear()
    bot = _run(monkeypatch, ccxt.InvalidNonce("server timestamp"))
    assert bot.status == "RUNNING"
    bot = _run(monkeypatch, ccxt.RequestTimeout("slow"))  # the warning is written once, not every minute
    assert bot.status == "RUNNING"
    with new_session() as db:
        assert len(db.scalars(select(BotEvent).where(BotEvent.kind == "warning")).all()) == 1
    # still unreachable after the grace time: now the bot stops and the owner is told
    service._network_since[bot.id] = datetime.now(UTC) - service.NETWORK_GRACE - timedelta(seconds=1)
    assert _run(monkeypatch, ccxt.NetworkError("down")).status == "ERROR"


def test_a_real_fault_stops_the_bot_at_once(client, monkeypatch):
    register(client)
    client.post("/api/bot/start")
    service._network_since.clear()
    assert _run(monkeypatch, ValueError("bug")).status == "ERROR"
