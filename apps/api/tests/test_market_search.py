from tests.conftest import register
from vektor.modules.marketdata import service


class Ex:
    calls = 0

    def load_markets(self):
        return {
            "BTC/USDT": {"spot": True, "quote": "USDT", "base": "BTC"},
            "PEPE/USDT": {"spot": True, "quote": "USDT", "base": "PEPE"},
            "ETH/BTC": {"spot": True, "quote": "BTC", "base": "ETH"},
            "OLD/USDT": {"spot": True, "quote": "USDT", "base": "OLD", "active": False},
        }

    def fetch_tickers(self):
        Ex.calls += 1
        t = {"last": 1.0, "percentage": 2.5, "quoteVolume": 10.0}
        return {"BTC/USDT": {**t, "quoteVolume": 900.0}, "PEPE/USDT": t, "ETH/BTC": t, "OLD/USDT": t}

    def fetch_ohlcv(self, symbol, tf, limit):
        return [[1_700_000_000_000 + i * 3_600_000, 1, 2, 0.5, 1.5, 10] for i in range(limit)]


def test_all_usdt_pairs_sorted_by_volume_and_cached(client, monkeypatch):
    monkeypatch.setattr(service, "client", lambda *a: Ex())
    monkeypatch.setattr(service, "_all_cache", None)
    Ex.calls = 0
    register(client)
    r = client.get("/api/market/tickers").json()
    assert [x["symbol"] for x in r["rows"]] == ["BTC/USDT", "PEPE/USDT"]  # other quotes and inactive pairs left out
    assert "BTC/USDT" in r["tracked"]
    client.get("/api/market/tickers")
    assert Ex.calls == 1  # the second visitor gets the kept list


def test_chart_of_an_untracked_coin_comes_live(client, monkeypatch):
    monkeypatch.setattr(service, "client", lambda *a: Ex())
    service._live_cache.clear()
    register(client)
    r = client.get("/api/market/candles?symbol=PEPE/USDT&tf=1h&limit=50").json()
    assert r["source"] == "live" and len(r["candles"]) == 50 and r["candles"][0][0] == 1_700_000_000
    assert client.get("/api/market/candles?symbol=NOPE/USDT&tf=1h").status_code == 404
