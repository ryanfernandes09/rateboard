"""In-memory snapshot of the policy rate.

A background loop refreshes the snapshot on a TTL. Requests serve the last
good snapshot when the Bank of Canada is briefly unreachable, and they wait
at least a minute between retries so a dead upstream is not hammered.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app import metrics
from app.boc import Announcement, Quote, RateUnavailable, SeriesData
from app.statcan import CpiReading

log = logging.getLogger(__name__)

RETRY_SECONDS = 60


@dataclass(frozen=True)
class Snapshot:
    series: SeriesData
    fetched_at: datetime
    stale: bool
    quotes: tuple[Quote, ...] = ()
    announcement: Announcement | None = None
    cpi: CpiReading | None = None


class RateCache:
    def __init__(self, fetcher, ttl_seconds: int):
        self._fetcher = fetcher
        self.ttl_seconds = ttl_seconds
        self._snapshot: Snapshot | None = None
        self._next_attempt_at: datetime | None = None
        self._lock = asyncio.Lock()

    @property
    def populated(self) -> bool:
        return self._snapshot is not None

    def age_seconds(self) -> float:
        if self._snapshot is None:
            return 0.0
        return (datetime.now(timezone.utc) - self._snapshot.fetched_at).total_seconds()

    async def refresh(self) -> None:
        async with self._lock:
            await self._refresh_locked()

    async def get(self) -> Snapshot:
        if self._snapshot is not None and not self._due():
            return self._snapshot
        try:
            await self.refresh()
        except Exception as exc:
            if self._snapshot is not None:
                return self._snapshot
            raise RateUnavailable("Bank of Canada rate data is unavailable") from exc
        if self._snapshot is None:
            raise RateUnavailable("Bank of Canada rate data is unavailable")
        return self._snapshot

    def _due(self) -> bool:
        now = datetime.now(timezone.utc)
        if self._next_attempt_at is not None and now < self._next_attempt_at:
            return False
        if self._snapshot is None:
            return True
        age = (now - self._snapshot.fetched_at).total_seconds()
        return age >= self.ttl_seconds

    async def _refresh_locked(self) -> None:
        started = time.perf_counter()
        try:
            result = await self._fetcher.fetch()
        except Exception:
            metrics.FETCHES.labels("error").inc()
            metrics.FETCH_DURATION.observe(time.perf_counter() - started)
            self._next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=RETRY_SECONDS)
            if self._snapshot is None:
                raise
            self._snapshot = Snapshot(
                series=self._snapshot.series,
                fetched_at=self._snapshot.fetched_at,
                stale=True,
                quotes=self._snapshot.quotes,
                announcement=self._snapshot.announcement,
                cpi=self._snapshot.cpi,
            )
            log.exception("Bank of Canada refresh failed; serving the previous snapshot")
            return

        metrics.FETCHES.labels("success").inc()
        metrics.FETCH_DURATION.observe(time.perf_counter() - started)
        fetched_at = datetime.now(timezone.utc)
        self._snapshot = Snapshot(
            series=result.series,
            fetched_at=fetched_at,
            stale=False,
            quotes=result.quotes,
            announcement=result.announcement,
            cpi=result.cpi,
        )
        self._next_attempt_at = fetched_at + timedelta(seconds=self.ttl_seconds)
        metrics.POLICY_RATE.set(float(result.series.observations[-1].rate))


def bind_cache_metrics(cache: RateCache) -> None:
    metrics.CACHE_AGE.set_function(cache.age_seconds)
    metrics.CACHE_POPULATED.set_function(lambda: 1 if cache.populated else 0)
