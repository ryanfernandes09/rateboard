"""JSON shapes returned by the public API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel

from app.boc import Announcement, Quote, Summary
from app.cache import Snapshot
from app.config import Settings
from app.statcan import CpiReading


def _num(value: Decimal) -> float:
    return float(value)


class ObservationModel(BaseModel):
    date: date
    rate: float


class PointModel(BaseModel):
    date: date
    rate: float
    kind: str


class QuoteModel(BaseModel):
    key: str
    label: str
    value: float
    date: date
    unit: str


class AnnouncementModel(BaseModel):
    date: date
    with_monetary_policy_report: bool


class CpiModel(BaseModel):
    value: float
    date: date
    change_12m: float | None
    source_url: str


class RateResponse(BaseModel):
    series_id: str
    label: str
    description: str
    unit: str
    terms_url: str
    source_url: str
    fetched_at: datetime
    stale: bool
    current: ObservationModel
    previous: ObservationModel | None
    change: float | None
    in_effect_since: date
    quotes: list[QuoteModel]
    next_announcement: AnnouncementModel | None
    cpi: CpiModel | None


class HistoryResponse(BaseModel):
    series_id: str
    label: str
    unit: str
    window_start: date
    window_end: date
    fetched_at: datetime
    stale: bool
    points: list[PointModel]


def rate_response(snapshot: Snapshot, settings: Settings, summary: Summary) -> RateResponse:
    series = snapshot.series
    previous = summary.previous
    return RateResponse(
        series_id=series.series_id,
        label=series.label,
        description=series.description,
        unit=series.unit,
        terms_url=series.terms_url,
        source_url=settings.source_url,
        fetched_at=snapshot.fetched_at,
        stale=snapshot.stale,
        current=ObservationModel(date=summary.current.date, rate=_num(summary.current.rate)),
        previous=(
            None
            if previous is None
            else ObservationModel(date=previous.date, rate=_num(previous.rate))
        ),
        change=None if summary.change is None else _num(summary.change),
        in_effect_since=summary.in_effect_since,
        quotes=[_quote(item) for item in snapshot.quotes],
        next_announcement=_announcement(snapshot.announcement),
        cpi=_cpi(snapshot.cpi),
    )


def _quote(item: Quote) -> QuoteModel:
    return QuoteModel(
        key=item.key,
        label=item.label,
        value=_num(item.value),
        date=item.date,
        unit=item.unit,
    )


def _announcement(item: Announcement | None) -> AnnouncementModel | None:
    if item is None:
        return None
    return AnnouncementModel(
        date=item.date,
        with_monetary_policy_report=item.with_monetary_policy_report,
    )


def _cpi(item: CpiReading | None) -> CpiModel | None:
    if item is None:
        return None
    return CpiModel(
        value=_num(item.value),
        date=item.date,
        change_12m=None if item.change_12m is None else _num(item.change_12m),
        source_url=item.source_url,
    )


def history_response(snapshot: Snapshot, summary: Summary) -> HistoryResponse:
    series = snapshot.series
    return HistoryResponse(
        series_id=series.series_id,
        label=series.label,
        unit=series.unit,
        window_start=summary.points[0].date,
        window_end=summary.current.date,
        fetched_at=snapshot.fetched_at,
        stale=snapshot.stale,
        points=[
            PointModel(date=point.date, rate=_num(point.rate), kind=point.kind)
            for point in summary.points
        ],
    )
