"""JSON shapes returned by the public API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel

from app.boc import Announcement, Quote, Summary, summarize
from app.cache import Snapshot
from app.config import Settings
from app.statcan import CPI_SOURCE_URL, CPI_VECTOR_ID

CONTRACT_VERSION = "1"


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
    series_id: str
    key: str
    label: str
    value: float
    date: date
    unit: str
    source_url: str


class AnnouncementModel(BaseModel):
    date: date
    with_monetary_policy_report: bool


class CpiModel(BaseModel):
    series_id: str
    value: float
    date: date
    change_12m: float | None
    fetched_at: datetime
    stale: bool
    source_url: str


class FigureModel(BaseModel):
    key: str
    series_id: str
    label: str
    value: float
    unit: str
    observation_date: date
    fetched_at: datetime
    stale: bool
    source_url: str


class CheckModel(BaseModel):
    name: str
    ok: bool


class ReadinessResponse(BaseModel):
    announcement_date: date | None
    publication_at: datetime | None
    ahead_of_publication: bool
    ready: bool
    checks: list[CheckModel]
    minutes_after_publication: int | None
    observation_date: date | None


class RateResponse(BaseModel):
    contract_version: str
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
    figures: list[FigureModel]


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
    figures = _figures(snapshot, settings)
    return RateResponse(
        contract_version=CONTRACT_VERSION,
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
        quotes=[_quote(item, settings) for item in snapshot.quotes],
        next_announcement=_announcement(snapshot.announcement),
        cpi=_cpi(snapshot),
        figures=figures,
    )


def contract_holds(snapshot: Snapshot, settings: Settings) -> bool:
    try:
        body = rate_response(snapshot, settings, summarize(snapshot.series))
    except Exception:
        return False
    if body.contract_version != CONTRACT_VERSION or not body.figures:
        return False
    required = {
        "series_id",
        "observation_date",
        "fetched_at",
        "stale",
        "source_url",
    }
    for figure in body.figures:
        payload = figure.model_dump()
        if not required <= payload.keys():
            return False
        if not figure.series_id or not figure.source_url:
            return False
    return True


def _quote(item: Quote, settings: Settings) -> QuoteModel:
    return QuoteModel(
        series_id=item.series_id,
        key=item.key,
        label=item.label,
        value=_num(item.value),
        date=item.date,
        unit=item.unit,
        source_url=f"{settings.valet_base_url}/observations/{item.series_id}/json",
    )


def _announcement(item: Announcement | None) -> AnnouncementModel | None:
    if item is None:
        return None
    return AnnouncementModel(
        date=item.date,
        with_monetary_policy_report=item.with_monetary_policy_report,
    )


def _cpi(snapshot: Snapshot) -> CpiModel | None:
    item = snapshot.cpi
    if item is None:
        return None
    return CpiModel(
        series_id=f"v{CPI_VECTOR_ID}",
        value=_num(item.value),
        date=item.date,
        change_12m=None if item.change_12m is None else _num(item.change_12m),
        fetched_at=snapshot.fetched_at,
        stale=snapshot.stale,
        source_url=item.source_url or CPI_SOURCE_URL,
    )


def _figures(snapshot: Snapshot, settings: Settings) -> list[FigureModel]:
    series = snapshot.series
    latest = series.observations[-1]
    figures = [
        FigureModel(
            key="policy_rate",
            series_id=series.series_id,
            label=series.label,
            value=_num(latest.rate),
            unit=_contract_unit(series.unit),
            observation_date=latest.date,
            fetched_at=snapshot.fetched_at,
            stale=snapshot.stale,
            source_url=settings.source_url,
        )
    ]
    for quote in snapshot.quotes:
        figures.append(
            FigureModel(
                key=quote.key,
                series_id=quote.series_id,
                label=quote.label,
                value=_num(quote.value),
                unit=_contract_unit(quote.unit),
                observation_date=quote.date,
                fetched_at=snapshot.fetched_at,
                stale=snapshot.stale,
                source_url=f"{settings.valet_base_url}/observations/{quote.series_id}/json",
            )
        )
    if snapshot.cpi is not None:
        figures.append(
            FigureModel(
                key="cpi",
                series_id=f"v{CPI_VECTOR_ID}",
                label="Consumer price index",
                value=_num(snapshot.cpi.value),
                unit="index",
                observation_date=snapshot.cpi.date,
                fetched_at=snapshot.fetched_at,
                stale=snapshot.stale,
                source_url=snapshot.cpi.source_url or CPI_SOURCE_URL,
            )
        )
    return figures


def _contract_unit(unit: str) -> str:
    if unit.lower().startswith("percent"):
        return "percent"
    return unit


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
