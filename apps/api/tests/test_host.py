from vektor.core.db import new_session
from vektor.modules.admin import host


def test_measurements_are_stored_and_the_speed_is_kept_between_tests(monkeypatch):
    monkeypatch.setattr(host, "bybit_ms", lambda: 42)
    monkeypatch.setattr(host, "download_mbps", lambda: 87.5)
    with new_session() as db:
        first = host.record(db, measure_speed=True)
        db.commit()
        assert first["bybit_ms"] == 42 and first["down_mbps"] == 87.5
        assert first["disk_total"] > 0 and first["disk_used"] >= 0
        monkeypatch.setattr(host, "download_mbps", lambda: 1.0)
        second = host.record(db, measure_speed=False)  # between speed tests the last value stays
        db.commit()
        assert second["down_mbps"] == 87.5
        assert host.latest(db)["bybit_ms"] == 42


def test_cpu_needs_two_samples():
    host._last_cpu = None
    assert host.cpu_percent() is None
    value = host.cpu_percent()
    assert value is None or 0 <= value <= 100
