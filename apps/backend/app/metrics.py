"""Prometheus metrics for the rate service."""

from __future__ import annotations

import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

REQUESTS = Counter(
    "rateboard_http_requests_total",
    "HTTP requests served by the backend.",
    ["method", "path", "status"],
)
REQUEST_DURATION = Histogram(
    "rateboard_http_request_duration_seconds",
    "HTTP request latency in seconds.",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
FETCHES = Counter(
    "rateboard_boc_fetch_total",
    "Bank of Canada Valet fetch attempts.",
    ["result"],
)
FETCH_DURATION = Histogram(
    "rateboard_boc_fetch_duration_seconds",
    "Bank of Canada Valet fetch latency in seconds.",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
POLICY_RATE = Gauge(
    "rateboard_policy_rate_percent",
    "Latest cached Bank of Canada policy interest rate.",
)
CACHE_AGE = Gauge(
    "rateboard_cache_age_seconds",
    "Seconds since the last successful Bank of Canada fetch.",
)
CACHE_POPULATED = Gauge(
    "rateboard_cache_populated",
    "1 when a policy-rate snapshot is cached, otherwise 0.",
)
SNAPSHOT_REJECTED = Counter(
    "rateboard_snapshot_rejected_total",
    "Fetched snapshots refused because a print failed a quality check.",
    ["reason"],
)
ANNOUNCEMENT_READY = Gauge(
    "rateboard_announcement_ready",
    "1 when the feed, cache, and rate contract are ready for an announcement.",
    ["announcement"],
)
ANNOUNCEMENT_MINUTES = Gauge(
    "rateboard_announcement_minutes_after_publication",
    "Minutes from 9:45 America/Toronto until the new policy-rate print was observed.",
    ["announcement"],
)


class MetricsMiddleware:
    """Records request counts and latency. The /metrics scrape is excluded."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") == "/metrics":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "")
        status_code = 500
        started = time.perf_counter()

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            REQUESTS.labels(method, path, str(status_code)).inc()
            REQUEST_DURATION.labels(method, path).observe(time.perf_counter() - started)


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
