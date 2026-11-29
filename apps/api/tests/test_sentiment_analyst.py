import json
from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import register
from tests.test_ai_gateway import FakeProvider
from tests.test_signals import seed
from vektor.ai import gateway
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.modules.sentiment import service as sentiment
from vektor.modules.sentiment.models import FearGreed


def api_rows(days=3):
    now = datetime(2026, 11, 29, tzinfo=UTC)
    return [
        {
            "value": str(20 + i),
            "value_classification": "Fear",
            "timestamp": str(int((now - timedelta(days=i)).timestamp())),
        }
        for i in range(days)
    ] + [{"value": "bad", "timestamp": "x"}, {"value": "150", "timestamp": "1"}]


def test_fear_greed_is_stored_idempotently_and_shown_with_source(client, monkeypatch):
    monkeypatch.setattr(sentiment, "fetch_fng", lambda limit=60: api_rows())
    register(client)
    with new_session() as db:
        queue.enqueue(db, "sentiment.fng", {}, max_attempts=1)
        db.commit()
    while queue.run_one():
        pass
    with new_session() as db:
        assert sentiment.store_fng(db, api_rows()) == 3  # same days again: updated, not duplicated
        db.commit()
        assert len(db.query(FearGreed).all()) == 3
    body = client.get("/api/market/sentiment").json()
    fg = body["fear_greed"]
    assert fg["latest"] == {"day": "2026-11-29", "value": 20, "label": "Fear"}
    assert [h["value"] for h in fg["history"]] == [22, 21, 20]
    assert "alternative.me" in fg["source"]["url"]
    assert body["news"] == {"available": False}


def test_sentiment_requires_login(client):
    assert client.get("/api/market/sentiment").status_code == 401


def test_analyst_without_provider_says_not_configured(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    monkeypatch.setattr(get_settings(), "ai_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "ai_fallback_provider", "")
    register(client)
    r = client.post("/api/analyst/report", json={"symbol": "BTC/USDT", "locale": "de"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_not_configured"


@pytest.fixture
def fake_ai(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "ai_fallback_provider", "")
    report = {
        "summary": "Aufwärtstrend auf 4h, 1h seitwärts.",
        "regime": "trend_up mit mittlerer Übereinstimmung",
        "scenarios": [
            {"name": "Fortsetzung", "condition": "Schluss über Widerstand", "invalidation": "Schluss unter EMA50"}
        ],
        "risks": ["Daten nur bis zur letzten Kerze"],
        "data_gaps": [],
        "confidence": "medium",
    }
    fake = FakeProvider(replies=[json.dumps(report)])
    gateway.set_provider_override("anthropic", fake)
    yield fake
    gateway.set_provider_override("anthropic", None)


def test_analyst_report_uses_only_computed_data(client, fake_ai):
    register(client)
    with new_session() as db:
        seed(db, "BTC/USDT")
    r = client.post("/api/analyst/report", json={"symbol": "BTC/USDT", "locale": "de"})
    assert r.status_code == 200, r.text
    assert r.json()["report"]["confidence"] == "medium"
    call = fake_ai.calls[0]
    assert "Language: German" in call["user"] and "<material>" in call["user"]
    assert "recommendation to trade" in call["system"]
    assert '"h4"' in call["user"] and '"fear_greed"' in call["user"]


def test_analyst_rejects_unknown_symbol(client):
    register(client)
    assert client.post("/api/analyst/report", json={"symbol": "FOO/BAR"}).status_code == 422
