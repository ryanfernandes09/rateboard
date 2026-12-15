"""Checks that stop a bad print from replacing the last good snapshot.

The policy rate must be a plausible percent and its observation date must not
move backwards. The US dollar quote is Canadian dollars per US dollar; a
percent unit or a percent-sized value is refused.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.boc import FetchResult

POLICY_MIN = Decimal("0")
POLICY_MAX = Decimal("25")
PERCENT_MAX = Decimal("30")
FX_MIN = Decimal("0.50")
FX_MAX = Decimal("2.50")


class PrintRejected(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def validate_print(result: FetchResult, previous_date: date | None) -> None:
    observations = result.series.observations
    if not observations:
        raise PrintRejected("policy_rate_missing")

    latest = observations[-1]
    unit = result.series.unit.lower()
    if not unit.startswith("percent"):
        raise PrintRejected("policy_rate_unit")
    if latest.rate < POLICY_MIN or latest.rate > POLICY_MAX:
        raise PrintRejected("policy_rate_range")

    if previous_date is not None and latest.date < previous_date:
        raise PrintRejected("policy_rate_date")

    for quote in result.quotes:
        if quote.key == "usd_cad":
            _validate_fx(quote.unit, quote.value)
            continue
        if quote.unit != "percent":
            raise PrintRejected("quote_unit")
        if quote.value < Decimal("0") or quote.value > PERCENT_MAX:
            raise PrintRejected("quote_range")


def _validate_fx(unit: str, value: Decimal) -> None:
    if unit != "cad_per_usd":
        raise PrintRejected("fx_unit")
    if value < FX_MIN or value > FX_MAX:
        raise PrintRejected("fx_range")
