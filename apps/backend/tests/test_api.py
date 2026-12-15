from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.boc import FetchResult, Observation, Quote, SeriesData, parse_series
from app.cache import RateCache
from app.config import Settings
from app.main import EXAMPLE_PATH, create_app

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


def test_rate_contract_puts_source_fields_on_every_figure():
    with _client(FakeFetcher()) as client:
        body = client.get("/api/v1/rate").json()
        example = client.get("/api/v1/rate/example").json()

    assert body["contract_version"] == "1"
    assert body["figures"]
    required = {
        "key",
        "series_id",
        "observation_date",
        "fetched_at",
        "stale",
        "source_url",
        "value",
        "unit",
    }
    for figure in body["figures"]:
        assert required <= figure.keys()
    policy = body["figures"][0]
    assert policy["key"] == "policy_rate"
    assert policy["series_id"] == "V39079"
    assert policy["unit"] == "percent"
    assert policy["observation_date"] == "2024-12-12"
    assert policy["stale"] is False
    assert policy["source_url"].endswith("/observations/V39079/json")

    pinned = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    assert example == pinned
    assert {figure["key"] for figure in pinned["figures"]} >= {"policy_rate", "usd_cad", "cpi"}
    for figure in pinned["figures"]:
        assert required <= figure.keys()
    assert pinned["figures"][1]["unit"] == "cad_per_usd"


def test_bad_print_keeps_the_previous_snapshot_and_counts_the_rejection():
    fetcher = SequenceFetcher(
        [
            FetchResult(series=SERIES),
            FetchResult(series=SERIES, quotes=(_fx_quote(unit="percent", value="1.4371"),)),
        ]
    )
    cache = RateCache(fetcher, ttl_seconds=3600)
    app = create_app(cache=cache, settings=SETTINGS)
    with TestClient(app) as client:
        assert client.get("/api/v1/rate").json()["stale"] is False
        cache._next_attempt_at = None
        cache.ttl_seconds = 0
        stale = client.get("/api/v1/rate")
        metrics = client.get("/metrics").text

    assert stale.status_code == 200
    assert stale.json()["stale"] is True
    assert stale.json()["current"]["rate"] == 3.25
    assert 'rateboard_snapshot_rejected_total{reason="fx_unit"}' in metrics


def test_date_moving_backward_is_refused():
    fetcher = SequenceFetcher(
        [
            FetchResult(series=SERIES),
            FetchResult(series=_ending("2024-01-02", "3.00")),
        ]
    )
    cache = RateCache(fetcher, ttl_seconds=3600)
    app = create_app(cache=cache, settings=SETTINGS)
    with TestClient(app) as client:
        cache._next_attempt_at = None
        cache.ttl_seconds = 0
        body = client.get("/api/v1/rate").json()

    assert body["stale"] is True
    assert body["current"]["date"] == "2024-12-12"


def test_unready_when_the_first_print_is_rejected():
    rejected = FetchResult(series=_ending("2024-12-12", "80"))
    fetcher = SequenceFetcher([rejected, rejected])
    cache = RateCache(fetcher, ttl_seconds=3600)
    app = create_app(cache=cache, settings=SETTINGS)
    with TestClient(app) as client:
        assert client.get("/readyz").status_code == 503
        assert client.get("/api/v1/rate").status_code == 503


def test_announcement_readiness_records_minutes_after_publication():
    clock = lambda: datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
    fetcher = SequenceFetcher(
        [
            FetchResult(series=_ending("2026-12-08", "2.50")),
            FetchResult(series=_ending("2026-12-09", "2.75")),
        ]
    )
    cache = RateCache(fetcher, ttl_seconds=3600, clock=clock)
    app = create_app(cache=cache, settings=SETTINGS)
    with TestClient(app) as client:
        before = client.get("/api/v1/readiness").json()
        cache._next_attempt_at = None
        cache.ttl_seconds = 0
        client.get("/api/v1/rate")
        after = client.get("/api/v1/readiness").json()

    assert before["announcement_date"] == "2026-12-09"
    assert before["ahead_of_publication"] is False
    assert before["minutes_after_publication"] is None
    assert before["ready"] is False
    assert after["observation_date"] == "2026-12-09"
    assert after["minutes_after_publication"] == 15
    assert after["ready"] is True
    assert after["checks"] == [
        {"name": "cache_populated", "ok": True},
        {"name": "snapshot_fresh", "ok": True},
        {"name": "rate_contract", "ok": True},
    ]


class SequenceFetcher:
    def __init__(self, results):
        self.results = list(results)

    async def fetch(self):
        return self.results.pop(0)


def _ending(day: str, rate: str) -> SeriesData:
    return SeriesData(
        series_id=SERIES.series_id,
        label=SERIES.label,
        description=SERIES.description,
        unit=SERIES.unit,
        terms_url=SERIES.terms_url,
        observations=(Observation(date=date.fromisoformat(day), rate=Decimal(rate)),),
    )


def _fx_quote(unit: str, value: str) -> Quote:
    return Quote(
        series_id="FXUSDCAD",
        key="usd_cad",
        label="US dollar",
        value=Decimal(value),
        date=date(2026, 12, 11),
        unit=unit,
    )
