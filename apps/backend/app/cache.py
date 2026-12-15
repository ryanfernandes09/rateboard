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
from datetime import date, datetime, time as clock_time, timedelta, timezone

from app import metrics
from app.boc import (
    ANNOUNCEMENTS,
    TORONTO,
    Announcement,
    Quote,
    RateUnavailable,
    SeriesData,
    next_announcement,
)
from app.quality import PrintRejected, validate_print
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
    def __init__(self, fetcher, ttl_seconds: int, clock=None):
        self._fetcher = fetcher
        self.ttl_seconds = ttl_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.settings = None
        self._snapshot: Snapshot | None = None
        self._next_attempt_at: datetime | None = None
        self._print_seen: tuple[date, datetime] | None = None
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

    def seconds_until_retry(self) -> int:
        if not self.populated or self.in_announcement_window():
            return min(60, self.ttl_seconds)
        delay = self._seconds_until_announcement_window()
        if delay is not None and delay < self.ttl_seconds:
            return delay
        return self.ttl_seconds

    def _seconds_until_announcement_window(self) -> int | None:
        local = self._local_now()
        event = next_announcement(local.date())
        if event is None:
            return None
        start = datetime.combine(event.date, clock_time(6, 0), tzinfo=TORONTO)
        if local >= start:
            return None
        return int((start - local).total_seconds())

    def in_announcement_window(self) -> bool:
        local = self._local_now()
        if not any(day == local.date() for day, _report in ANNOUNCEMENTS):
            return False
        return clock_time(6, 0) <= local.time() <= clock_time(13, 0)

    def _due(self) -> bool:
        now = self._now()
        if self._snapshot is None:
            return True
        if (
            self._next_attempt_at is not None
            and now < self._next_attempt_at
            and not self.in_announcement_window()
        ):
            return False
        age = (now - self._snapshot.fetched_at).total_seconds()
        return age >= self.seconds_until_retry()

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        return now.astimezone(timezone.utc)

    def _local_now(self) -> datetime:
        return self._now().astimezone(TORONTO)

    async def _refresh_locked(self) -> None:
        started = time.perf_counter()
        try:
            result = await self._fetcher.fetch()
        except Exception:
            metrics.FETCHES.labels("error").inc()
            metrics.FETCH_DURATION.observe(time.perf_counter() - started)
            self._next_attempt_at = self._now() + timedelta(seconds=RETRY_SECONDS)
            if self._snapshot is None:
                raise
            self._mark_stale()
            log.exception("Bank of Canada refresh failed; serving the previous snapshot")
            self._publish_readiness()
            return

        metrics.FETCH_DURATION.observe(time.perf_counter() - started)
        previous = self._snapshot
        previous_date = None
        if previous is not None and previous.series.observations:
            previous_date = previous.series.observations[-1].date
        try:
            validate_print(result, previous_date)
        except PrintRejected as exc:
            metrics.FETCHES.labels("rejected").inc()
            metrics.SNAPSHOT_REJECTED.labels(exc.reason).inc()
            self._next_attempt_at = self._now() + timedelta(seconds=RETRY_SECONDS)
            log.warning("refusing snapshot: %s", exc.reason)
            if self._snapshot is None:
                raise
            self._mark_stale()
            self._publish_readiness()
            return

        metrics.FETCHES.labels("success").inc()
        fetched_at = self._now()
        self._snapshot = Snapshot(
            series=result.series,
            fetched_at=fetched_at,
            stale=False,
            quotes=result.quotes,
            announcement=result.announcement,
            cpi=result.cpi,
        )
        self._note_print(previous_date, self._snapshot.series.observations[-1].date, fetched_at)
        self._next_attempt_at = fetched_at + timedelta(seconds=self.seconds_until_retry())
        metrics.POLICY_RATE.set(float(result.series.observations[-1].rate))
        self._publish_readiness()

    def _mark_stale(self) -> None:
        if self._snapshot is None:
            return
        self._snapshot = Snapshot(
            series=self._snapshot.series,
            fetched_at=self._snapshot.fetched_at,
            stale=True,
            quotes=self._snapshot.quotes,
            announcement=self._snapshot.announcement,
            cpi=self._snapshot.cpi,
        )

    def _note_print(self, previous_date: date | None, latest: date, seen_at: datetime) -> None:
        if previous_date is None:
            return
        crossed = [day for day, _report in ANNOUNCEMENTS if previous_date < day <= latest]
        if not crossed:
            return
        announcement = crossed[-1]
        if self._print_seen is not None and self._print_seen[0] == announcement:
            return
        self._print_seen = (announcement, seen_at)

    def _publish_readiness(self) -> None:
        from app.readiness import publish_readiness

        publish_readiness(self)


def bind_cache_metrics(cache: RateCache) -> None:
    metrics.CACHE_AGE.set_function(cache.age_seconds)
    metrics.CACHE_POPULATED.set_function(lambda: 1 if cache.populated else 0)
