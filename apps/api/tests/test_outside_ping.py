import httpx

from vektor.core.config import get_settings
from vektor.jobs import worker


def test_no_ping_without_an_https_address(monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "get", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(get_settings(), "healthcheck_url", "")
    assert worker.ping_outside() is False
    monkeypatch.setattr(get_settings(), "healthcheck_url", "http://plain.example/ping")
    assert worker.ping_outside() is False
    assert calls == []


def test_ping_failure_never_breaks_the_worker(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", down)
    monkeypatch.setattr(get_settings(), "healthcheck_url", "https://hc-ping.example/abc")
    assert worker.ping_outside() is False
    monkeypatch.setattr(httpx, "get", lambda *a, **k: None)
    assert worker.ping_outside() is True
