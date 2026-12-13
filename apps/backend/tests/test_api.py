from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.boc import FetchResult, parse_series
from app.cache import RateCache
from app.config import Settings
from app.main import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "valet_sample.json"
SERIES = parse_series(json.loads(FIXTURE.read_text()), "V39079")
SETTINGS = Settings(
    series_id="V39079",
    lookback_days=1825,
    cache_ttl_seconds=3600,
    http_timeout_seconds=5,
    valet_base_url="https://www.bankofcanada.ca/valet",
)


class FakeFetcher:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls = 0

    async def fetch(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return FetchResult(series=SERIES)


def _client(fetcher: FakeFetcher) -> TestClient:
    cache = RateCache(fetcher, ttl_seconds=3600)
    app = create_app(cache=cache, settings=SETTINGS)
    return TestClient(app)


def test_rate_and_history_come_from_one_fetch():
    fetcher = FakeFetcher()
    with _client(fetcher) as client:
        rate = client.get("/api/v1/rate")
        history = client.get("/api/v1/history")
        ready = client.get("/readyz")
        metrics = client.get("/metrics")

    assert rate.status_code == 200
    body = rate.json()
    assert body["current"] == {"date": "2024-12-12", "rate": 3.25}
    assert body["previous"] == {"date": "2024-07-25", "rate": 4.5}
    assert body["change"] == -1.25
    assert body["in_effect_since"] == "2024-12-11"
    assert body["stale"] is False
    assert body["series_id"] == "V39079"
    assert "V39079" in body["source_url"]

    assert history.status_code == 200
    points = history.json()["points"]
    assert points[0]["kind"] == "window_start"
    assert points[-1] == {"date": "2024-12-11", "rate": 3.25, "kind": "change"}
    assert ready.status_code == 200
    assert fetcher.calls == 1

    text = metrics.text
    assert "rateboard_policy_rate_percent 3.25" in text
    assert "rateboard_http_requests_total" in text
    assert 'path="/metrics"' not in text


def test_upstream_failure_keeps_the_process_up_and_unready():
    fetcher = FakeFetcher(error=RuntimeError("valet down"))
    with _client(fetcher) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
        failed = client.get("/api/v1/rate")

    assert failed.status_code == 503
    assert failed.json()["detail"] == "Bank of Canada rate data is unavailable"


def test_failed_refresh_serves_the_previous_snapshot():
    fetcher = FakeFetcher()
    cache = RateCache(fetcher, ttl_seconds=3600)
    app = create_app(cache=cache, settings=SETTINGS)
    with TestClient(app) as client:
        assert client.get("/api/v1/rate").status_code == 200
        fetcher.error = RuntimeError("valet down")
        cache._next_attempt_at = None
        cache.ttl_seconds = 0
        stale = client.get("/api/v1/rate")

    assert stale.status_code == 200
    assert stale.json()["stale"] is True
    assert stale.headers["X-Rateboard-Stale"] == "true"
    assert stale.json()["current"]["rate"] == 3.25
