import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import insert

from tests.conftest import register
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.modules.backtest.models import BacktestRun
from vektor.modules.backtest.service import _json
from vektor.modules.marketdata.models import Candle, Instrument

BODY = {"strategy": "volatility_breakout", "symbol": "SOL/USDT", "years": 1}


def seed(days=100, symbol="SOL/USDT"):
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    n = days * 96
    t = np.arange(n)
    closes = 100 + 10 * np.sin(t / 300) + 0.002 * t + np.sin(t / 7)
    rows = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        rows.append(
            {
                "exchange": "bybit",
                "symbol": symbol,
                "timeframe": "15m",
                "ts": end - timedelta(minutes=15 * (n - i)),
                "open": Decimal(f"{o:.4f}"),
                "high": Decimal(f"{max(o, c) * 1.002:.4f}"),
                "low": Decimal(f"{min(o, c) * 0.998:.4f}"),
                "close": Decimal(f"{c:.4f}"),
                "volume": Decimal(str(100 + (i % 50) * 3)),
            }
        )
    with new_session() as db:
        db.add(
            Instrument(
                exchange="bybit",
                symbol=symbol,
                base=symbol.split("/")[0],
                quote="USDT",
                qty_step=Decimal("0.001"),
                min_qty=Decimal("0.001"),
                min_notional=Decimal("5"),
                price_tick=Decimal("0.01"),
                updated_at=end,
            )
        )
        db.execute(insert(Candle), rows)
        db.commit()


def test_rejects_unknown_strategy_or_symbol(client):
    register(client)
    assert client.post("/api/backtests", json={**BODY, "strategy": "nope"}).status_code == 422
    assert client.post("/api/backtests", json={**BODY, "symbol": "DOGE/EUR"}).status_code == 422
    assert client.post("/api/backtests", json={**BODY, "years": 9}).status_code == 422


def test_one_run_at_a_time_and_owner_only(client):
    register(client)
    r = client.post("/api/backtests", json=BODY)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    run_id = r.json()["id"]
    busy = client.post("/api/backtests", json=BODY)
    assert busy.status_code == 429 and busy.json()["error"]["code"] == "backtest_busy"
    client.post("/api/auth/logout")
    register(client, email="max@example.org", name="Max")
    assert client.get("/api/backtests").json() == []
    assert client.get(f"/api/backtests/{run_id}").status_code == 404


def test_without_data_the_run_fails_honestly(client):
    register(client)
    run_id = client.post("/api/backtests", json=BODY).json()["id"]
    while queue.run_one():
        pass
    r = client.get(f"/api/backtests/{run_id}").json()
    assert r["status"] == "failed" and r["error"] == "not_enough_data" and r["result"] is None
    # a failed run no longer blocks a new one
    assert client.post("/api/backtests", json=BODY).status_code == 202


def test_run_stores_in_and_out_of_sample(client):
    register(client)
    seed()
    run_id = client.post("/api/backtests", json=BODY).json()["id"]
    while queue.run_one():
        pass
    r = client.get(f"/api/backtests/{run_id}").json()
    assert r["status"] == "done", r
    res = r["result"]
    assert set(res) >= {"in_sample", "out_of_sample", "equity", "trades", "data", "params"}
    assert res["data"]["candles"] >= 96 * 90 and res["data"]["from"] < res["data"]["split"] < res["data"]["to"]
    assert 2 <= len(res["equity"]) <= 401
    assert r["summary"]["oos_trades"] == res["out_of_sample"]["trades"]
    json.dumps(res, allow_nan=False)
    assert client.get("/api/backtests").json()[0]["id"] == run_id
    with new_session() as db:
        assert db.get(BacktestRun, uuid.UUID(run_id)).strategy_version


def test_json_cleaning():
    assert _json({"a": np.float64("nan"), "b": [np.int64(3), float("inf")], "c": None}) == {
        "a": None,
        "b": [3.0, None],
        "c": None,
    }
