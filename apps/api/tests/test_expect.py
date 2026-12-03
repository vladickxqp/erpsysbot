from vektor.modules.bot import expect


def test_stats_from_the_test_results():
    s = expect._combo_stats({"trades": 40, "win_rate": 40.0, "avg_win": 2.0, "avg_loss": -1.0})
    assert s == {"tested_trades": 40, "win_rate": 40.0, "payoff": 2.0, "expected_r": 0.2}
    assert expect._combo_stats({"trades": 0}) is None


def test_simulation_is_repeatable_and_sensible():
    good = [{"tested_trades": 40, "win_rate": 40.0, "payoff": 3.0}]
    a, b = expect.simulate(good), expect.simulate(good)
    assert a == b  # seeded: the page shows the same numbers on every visit
    assert 0 < a["below_after_30"] < a["below_after_10"] < 100  # more trades, less chance to be behind
    sure = expect.simulate([{"tested_trades": 1, "win_rate": 100.0, "payoff": 1.0}])
    assert sure["streak_in_20"] == 0 and sure["below_after_30"] == 0


def test_endpoint_without_combinations(client):
    from tests.conftest import register

    register(client)
    r = client.get("/api/bot/expectations")
    assert r.status_code == 200 and r.json() == {"combos": [], "portfolio": None}
