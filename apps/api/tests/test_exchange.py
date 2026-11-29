import pytest
from sqlalchemy import select

from tests.conftest import register
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.modules.exchange import service
from vektor.modules.exchange.models import ExchangeCredential
from vektor.modules.identity.models import AuditEntry

KEY = "AbCdEf1234567890XyZ1"
SECRET = "S3cr3tS3cr3tS3cr3tS3cr3tS3cr3tS3cr3tAb"


class FakeBybit:
    def __init__(self, perms, fail=None):
        self.perms, self.fail = perms, fail

    def privateGetV5UserQueryApi(self):  # noqa: N802 - ccxt method name
        if self.fail:
            raise self.fail
        if self.perms is None:
            raise RuntimeError("not supported on this server")
        return {"result": {"permissions": self.perms, "readOnly": 0, "ips": ["*"], "expiredAt": "2027-02-27T00:00:00Z"}}

    def fetch_balance(self):
        return {"total": {"USDT": 100.5, "BTC": 0, "SOL": 0.25}}


@pytest.fixture
def ex(monkeypatch):
    monkeypatch.setattr(get_settings(), "credentials_key", "ab" * 32)
    state = {"client": FakeBybit({"Spot": ["SpotTrade"], "Wallet": ["AccountTransfer"]})}
    seen = {}

    def private_client(exchange_id, environment, api_key, secret):
        seen.update(exchange=exchange_id, environment=environment, key=api_key, secret=secret)
        return state["client"]

    monkeypatch.setattr(service, "private_client", private_client)
    return state, seen


def test_not_configured_without_master_key(client):
    register(client)
    assert client.get("/api/exchange/credentials/live").json() == {
        "configured": False,
        "connected": False,
        "environment": "live",
    }
    r = client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 503 and r.json()["error"]["code"] == "credentials_not_configured"


def test_trade_only_key_is_stored_encrypted_and_never_returned(client, ex):
    state, seen = ex
    register(client)
    r = client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] and body["key_hint"] == "…XyZ1" and body["live_trading"] is False
    assert body["balance"] == {"SOL": "0.25", "USDT": "100.5"}
    assert body["permissions"]["withdraw"] is False and body["permissions"]["ip_bound"] is False
    assert SECRET not in r.text and KEY not in r.text
    assert SECRET not in client.get("/api/exchange/credentials/live").text
    with new_session() as db:
        row = db.scalars(select(ExchangeCredential)).one()
        assert SECRET.encode() not in row.sealed and KEY.encode() not in row.sealed
        assert service.unseal(row) == (KEY, SECRET)
        assert db.scalar(select(AuditEntry.id).where(AuditEntry.action == "exchange_key_connected"))
    # refresh uses the stored key
    seen.clear()
    assert client.post("/api/exchange/credentials/live/refresh").status_code == 200
    assert seen["secret"] == SECRET
    assert client.delete("/api/exchange/credentials/live").status_code == 204
    assert client.get("/api/exchange/credentials/live").json()["connected"] is False


def test_key_with_withdraw_permission_is_refused(client, ex):
    state, _ = ex
    state["client"] = FakeBybit({"Spot": ["SpotTrade"], "Wallet": ["AccountTransfer", "Withdraw"]})
    register(client)
    r = client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 422 and r.json()["error"]["code"] == "withdraw_not_allowed"
    with new_session() as db:
        assert db.scalars(select(ExchangeCredential)).first() is None
        assert db.scalar(select(AuditEntry.id).where(AuditEntry.action == "exchange_key_refused"))


def test_invalid_key_is_reported_without_echoing_it(client, ex):
    import ccxt

    state, _ = ex
    state["client"] = FakeBybit({}, fail=ccxt.AuthenticationError(f"bybit {{'apiKey': '{KEY}'}} invalid"))
    register(client)
    r = client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 422 and r.json()["error"]["code"] == "exchange_key_invalid"
    assert KEY not in r.text


def test_ciphertext_is_bound_to_its_owner(ex):
    import uuid

    from cryptography.exceptions import InvalidTag

    a, b = uuid.uuid4(), uuid.uuid4()
    sealed = service.seal(a, "bybit", "demo", KEY, SECRET)
    with pytest.raises(InvalidTag):
        service.unseal(
            ExchangeCredential(owner_id=b, environment="demo", exchange="bybit", sealed=sealed, key_hint="x")
        )
    with pytest.raises(InvalidTag):  # a demo key cannot be read as the live key
        service.unseal(
            ExchangeCredential(owner_id=a, environment="live", exchange="bybit", sealed=sealed, key_hint="x")
        )


def test_malformed_input_is_rejected(client, ex):
    register(client)
    r = client.put("/api/exchange/credentials/live", json={"api_key": "short", "api_secret": SECRET})
    assert r.status_code == 422


def test_demo_key_is_separate_and_tolerates_missing_permission_query(client, ex):
    state, seen = ex
    register(client)
    client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    state["client"] = FakeBybit(None)  # the demo server does not answer /user/query-api
    r = client.put("/api/exchange/credentials/demo", json={"api_key": "Demo" + KEY, "api_secret": SECRET})
    assert r.status_code == 200, r.text
    body = r.json()
    assert seen["environment"] == "demo" and body["environment"] == "demo"
    assert body["permissions"]["known"] is False and body["balance"]["USDT"] == "100.5"
    assert client.get("/api/exchange/credentials/live").json()["key_hint"] == "…XyZ1"
    with new_session() as db:
        assert len(db.scalars(select(ExchangeCredential)).all()) == 2
    # a live key must answer the permission query
    r = client.put("/api/exchange/credentials/live", json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 422 and r.json()["error"]["code"] == "exchange_check_failed"


def test_unknown_environment_is_rejected(client, ex):
    register(client)
    assert client.get("/api/exchange/credentials/testnet").status_code == 422
