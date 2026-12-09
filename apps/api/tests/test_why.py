from tests.conftest import register


def test_why_lists_every_combination_of_the_bot(client):
    register(client)
    client.put("/api/bot", json={"strategies": ["donchian_trend"], "symbols": ["BTC/USDT", "ETH/USDT"]})
    r = client.get("/api/bot/why")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "STOPPED"
    assert {(x["strategy"], x["symbol"]) for x in data["rows"]} == {
        ("donchian_trend", "BTC/USDT"),
        ("donchian_trend", "ETH/USDT"),
    }
    assert all(x["last_signal"] is None and x["side"] == "long" for x in data["rows"])
