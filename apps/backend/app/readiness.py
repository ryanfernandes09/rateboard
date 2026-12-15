"""Announcement-morning readiness.

On a decision date the cache refreshes every minute from 06:00 through 13:00
America/Toronto. Before 09:45 the feed, cache, and rate contract must already
be healthy. After publication, the first accepted print whose observation
date reaches that announcement is timed in minutes from 09:45.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

from app import metrics
from app.boc import TORONTO, next_announcement

PUBLICATION_TIME = time(9, 45)


@dataclass(frozen=True)
class Readiness:
    announcement_date: date | None
    publication_at: datetime | None
    ahead_of_publication: bool
    ready: bool
    checks: tuple[tuple[str, bool], ...]
    minutes_after_publication: int | None
    observation_date: date | None


def assess(cache) -> Readiness:
    local = cache._local_now()
    event = next_announcement(local.date())
    checks = _checks(cache)
    healthy = all(ok for _name, ok in checks)
    observation = _observation_date(cache)
    if event is None:
        return Readiness(None, None, False, False, checks, None, observation)

    publication = datetime.combine(event.date, PUBLICATION_TIME, tzinfo=TORONTO)
    ahead = local < publication
    minutes = _minutes(cache, event.date, publication)
    ready = healthy if ahead else healthy and minutes is not None
    return Readiness(
        announcement_date=event.date,
        publication_at=publication,
        ahead_of_publication=ahead,
        ready=ready,
        checks=checks,
        minutes_after_publication=minutes,
        observation_date=observation,
    )


def publish_readiness(cache) -> Readiness:
    report = assess(cache)
    if report.announcement_date is not None:
        label = report.announcement_date.isoformat()
        metrics.ANNOUNCEMENT_READY.labels(label).set(1 if report.ready else 0)
        if report.minutes_after_publication is not None:
            metrics.ANNOUNCEMENT_MINUTES.labels(label).set(report.minutes_after_publication)
    return report


def _checks(cache) -> tuple[tuple[str, bool], ...]:
    snapshot = cache._snapshot
    populated = snapshot is not None
    fresh = bool(populated and not snapshot.stale)
    contract = False
    if populated and cache.settings is not None:
        from app.schemas import contract_holds

        contract = contract_holds(snapshot, cache.settings)
    return (
        ("cache_populated", populated),
        ("snapshot_fresh", fresh),
        ("rate_contract", contract),
    )


def _observation_date(cache) -> date | None:
    snapshot = cache._snapshot
    if snapshot is None or not snapshot.series.observations:
        return None
    return snapshot.series.observations[-1].date


def _minutes(cache, announcement: date, publication: datetime) -> int | None:
    seen = cache._print_seen
    if seen is None or seen[0] != announcement:
        return None
    delta = seen[1].astimezone(TORONTO) - publication
    return int(round(delta.total_seconds() / 60))
