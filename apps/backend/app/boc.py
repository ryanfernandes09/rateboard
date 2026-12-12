"""Bank of Canada Valet client and policy-rate shaping.

The published series is business-daily. The policy rate itself only changes
on a decision date, so the daily file is collapsed to those steps. The first
point is the start of the requested window, which is not always a decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Sequence

import httpx

from app.config import Settings

USER_AGENT = "rateboard/0.1 (+https://github.com/ryanfernandes09/rateboard)"


class RateUnavailable(Exception):
    """Raised when no policy-rate snapshot can be served."""


@dataclass(frozen=True)
class Observation:
    date: date
    rate: Decimal


@dataclass(frozen=True)
class Point:
    date: date
    rate: Decimal
    kind: str  # "window_start" or "change"


@dataclass(frozen=True)
class SeriesData:
    series_id: str
    label: str
    description: str
    unit: str
    terms_url: str
    observations: tuple[Observation, ...]


@dataclass(frozen=True)
class Summary:
    current: Observation
    previous: Point | None
    change: Decimal | None
    in_effect_since: date
    points: tuple[Point, ...]


def parse_series(payload: dict, series_id: str) -> SeriesData:
    detail = (payload.get("seriesDetail") or {}).get(series_id)
    if not isinstance(detail, dict):
        raise ValueError(f"series {series_id} missing from Valet response")

    observations: list[Observation] = []
    for row in payload.get("observations") or []:
        if not isinstance(row, dict):
            continue
        raw_date = row.get("d")
        cell = row.get(series_id) or {}
        raw_value = cell.get("v") if isinstance(cell, dict) else None
        if not raw_date or raw_value in (None, ""):
            continue
        observations.append(
            Observation(date=date.fromisoformat(str(raw_date)), rate=Decimal(str(raw_value)))
        )

    observations.sort(key=lambda item: item.date)
    if not observations:
        raise ValueError("Valet response contained no observations")

    metadata = detail.get("metadata") or {}
    terms = payload.get("terms") or {}
    return SeriesData(
        series_id=series_id,
        label=str(detail.get("label") or series_id),
        description=str(detail.get("description") or ""),
        unit=str(metadata.get("unit") or "Percent"),
        terms_url=str(terms.get("url") or "https://www.bankofcanada.ca/terms/"),
        observations=tuple(observations),
    )


def annotate(observations: Sequence[Observation]) -> list[Point]:
    if not observations:
        raise ValueError("observations must not be empty")

    first = observations[0]
    points = [Point(first.date, first.rate, "window_start")]
    previous = first.rate
    for item in observations[1:]:
        if item.rate != previous:
            points.append(Point(item.date, item.rate, "change"))
            previous = item.rate
    return points


def summarize(series: SeriesData) -> Summary:
    points = tuple(annotate(series.observations))
    current = series.observations[-1]

    previous: Point | None = None
    for index in range(len(points) - 1, 0, -1):
        point = points[index]
        if point.kind == "change" and point.rate == current.rate:
            previous = points[index - 1]
            break

    in_effect_since = points[0].date
    for point in reversed(points):
        if point.kind == "change" and point.rate == current.rate:
            in_effect_since = point.date
            break

    change = (current.rate - previous.rate) if previous is not None else None
    return Summary(
        current=current,
        previous=previous,
        change=change,
        in_effect_since=in_effect_since,
        points=points,
    )


class BocClient:
    """Fetches one Valet series. One client is created per refresh."""

    def __init__(self, settings: Settings):
        self._settings = settings

    async def fetch(self) -> SeriesData:
        start = datetime.now(timezone.utc).date() - timedelta(days=self._settings.lookback_days)
        url = (
            f"{self._settings.valet_base_url}/observations/"
            f"{self._settings.series_id}/json"
        )
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            response = await client.get(
                url,
                params={"start_date": start.isoformat(), "order_dir": "asc"},
            )
            response.raise_for_status()
            payload = response.json()
        return parse_series(payload, self._settings.series_id)
