"""JSON shapes returned by the public API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel

from app.boc import Summary
from app.cache import Snapshot
from app.config import Settings


def _num(value: Decimal) -> float:
    return float(value)


class ObservationModel(BaseModel):
    date: date
    rate: float


class PointModel(BaseModel):
    date: date
    rate: float
    kind: str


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
