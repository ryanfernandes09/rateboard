"""Bank of Canada Valet client and policy-rate shaping.

The published series is business-daily. The policy rate itself only changes
on a decision date, so the daily file is collapsed to those steps. The first
point is the start of the requested window, which is not always a decision.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Sequence
from zoneinfo import ZoneInfo

import httpx

from app.config import Settings
from app.statcan import CpiReading, fetch_cpi

log = logging.getLogger(__name__)

USER_AGENT = "rateboard/0.1 (+https://github.com/ryanfernandes09/rateboard)"
TORONTO = ZoneInfo("America/Toronto")

# Latest published value of each series. Weekly series need a window long
# enough to include their most recent print.
MARKET_SERIES = (
    ("AVG.INTWO", "corra", "CORRA", "percent"),
    ("BD.CDN.2YR.DQ.YLD", "bond_2y", "2-year", "percent"),
    ("BD.CDN.5YR.DQ.YLD", "bond_5y", "5-year", "percent"),
    ("BD.CDN.10YR.DQ.YLD", "bond_10y", "10-year", "percent"),
    ("V80691311", "prime", "Prime rate", "percent"),
    ("V80691335", "mortgage_5y", "5-year conventional mortgage", "percent"),
    ("FXUSDCAD", "usd_cad", "US dollar", "cad_per_usd"),
)

# Fixed announcement dates from the Bank's published schedules for 2026 and 2027.
# True marks a date that also releases the Monetary Policy Report.
ANNOUNCEMENTS = (
    (date(2026, 1, 28), True),
    (date(2026, 3, 18), False),
    (date(2026, 4, 29), True),
    (date(2026, 6, 10), False),
    (date(2026, 7, 15), True),
    (date(2026, 9, 2), False),
    (date(2026, 10, 28), True),
    (date(2026, 12, 9), False),
    (date(2027, 1, 27), True),
    (date(2027, 3, 3), False),
    (date(2027, 4, 28), True),
    (date(2027, 6, 2), False),
    (date(2027, 7, 21), True),
    (date(2027, 9, 8), False),
    (date(2027, 10, 27), True),
    (date(2027, 12, 8), False),
)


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


@dataclass(frozen=True)
class Quote:
    series_id: str
    key: str
    label: str
    value: Decimal
    date: date
    unit: str


@dataclass(frozen=True)
class Announcement:
    date: date
    with_monetary_policy_report: bool


@dataclass(frozen=True)
class FetchResult:
    series: SeriesData
    quotes: tuple[Quote, ...] = ()
    announcement: Announcement | None = None
    cpi: CpiReading | None = None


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


def next_announcement(today: date) -> Announcement | None:
    for day, with_report in ANNOUNCEMENTS:
        if day >= today:
            return Announcement(date=day, with_monetary_policy_report=with_report)
    return None


def latest_quotes(payload: dict) -> tuple[Quote, ...]:
    latest: dict[str, tuple[date, Decimal]] = {}
    for row in payload.get("observations") or []:
        if not isinstance(row, dict) or not row.get("d"):
            continue
        observed = date.fromisoformat(str(row["d"]))
        for series_id, _key, _label, _unit in MARKET_SERIES:
            cell = row.get(series_id) or {}
            raw = cell.get("v") if isinstance(cell, dict) else None
            if raw in (None, ""):
                continue
            previous = latest.get(series_id)
            if previous is None or observed > previous[0]:
                latest[series_id] = (observed, Decimal(str(raw)))

    quotes: list[Quote] = []
    for series_id, key, label, unit in MARKET_SERIES:
        found = latest.get(series_id)
        if found is None:
            continue
        quotes.append(
            Quote(
                series_id=series_id,
                key=key,
                label=label,
                value=found[1],
                date=found[0],
                unit=unit,
            )
        )
    return tuple(quotes)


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

    async def fetch(self) -> FetchResult:
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            series = await self._fetch_policy(client)
            quotes = await self._fetch_quotes(client)
            cpi = await self._fetch_cpi(client)
        today = datetime.now(TORONTO).date()
        return FetchResult(
            series=series,
            quotes=quotes,
            announcement=next_announcement(today),
            cpi=cpi,
        )

    async def _fetch_policy(self, client: httpx.AsyncClient) -> SeriesData:
        start = datetime.now(timezone.utc).date() - timedelta(days=self._settings.lookback_days)
        url = (
            f"{self._settings.valet_base_url}/observations/"
            f"{self._settings.series_id}/json"
        )
        response = await client.get(
            url,
            params={"start_date": start.isoformat(), "order_dir": "asc"},
        )
        response.raise_for_status()
        return parse_series(response.json(), self._settings.series_id)

    async def _fetch_quotes(self, client: httpx.AsyncClient) -> tuple[Quote, ...]:
        names = ",".join(series_id for series_id, _key, _label, _unit in MARKET_SERIES)
        url = f"{self._settings.valet_base_url}/observations/{names}/json"
        try:
            response = await client.get(url, params={"recent": 90})
            response.raise_for_status()
            return latest_quotes(response.json())
        except Exception:
            log.exception("market series fetch failed")
            return ()

    async def _fetch_cpi(self, client: httpx.AsyncClient) -> CpiReading | None:
        try:
            return await fetch_cpi(client)
        except Exception:
            log.exception("consumer price index fetch failed")
            return None
