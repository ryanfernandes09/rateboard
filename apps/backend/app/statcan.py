"""Statistics Canada consumer price index.

The all-items index for Canada is vector v41690973, monthly, 2002 = 100.
The 12-month change is the latest index compared with the same month a year earlier.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import httpx

CPI_VECTOR_ID = 41690973
CPI_URL = "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods"
CPI_SOURCE_URL = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401"


@dataclass(frozen=True)
class CpiReading:
    value: Decimal
    date: date
    change_12m: Decimal | None
    source_url: str = CPI_SOURCE_URL


def parse_cpi(payload: object) -> CpiReading:
    if not isinstance(payload, list) or not payload:
        raise ValueError("Statistics Canada response was empty")
    item = payload[0]
    if not isinstance(item, dict) or item.get("status") != "SUCCESS":
        raise ValueError("Statistics Canada request failed")

    points = (item.get("object") or {}).get("vectorDataPoint") or []
    rows: list[tuple[date, Decimal]] = []
    for point in points:
        if not isinstance(point, dict):
            continue
        raw_date = point.get("refPer")
        raw_value = point.get("value")
        if not raw_date or raw_value is None:
            continue
        rows.append((date.fromisoformat(str(raw_date)), Decimal(str(raw_value))))
    if not rows:
        raise ValueError("Statistics Canada response contained no CPI points")

    rows.sort(key=lambda item: item[0])
    latest_date, latest = rows[-1]
    year_ago = latest_date.replace(year=latest_date.year - 1)
    prior = next((value for observed, value in rows if observed == year_ago), None)
    change = None if prior in (None, 0) else (latest / prior - 1) * 100
    return CpiReading(value=latest, date=latest_date, change_12m=change)


async def fetch_cpi(client: httpx.AsyncClient) -> CpiReading:
    response = await client.post(
        CPI_URL,
        json=[{"vectorId": CPI_VECTOR_ID, "latestN": 13}],
    )
    response.raise_for_status()
    return parse_cpi(response.json())
