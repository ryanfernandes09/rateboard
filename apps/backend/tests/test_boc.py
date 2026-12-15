import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.boc import latest_quotes, next_announcement, parse_series, summarize
from app.statcan import parse_cpi

FIXTURE = Path(__file__).parent / "fixtures" / "valet_sample.json"


def _series():
    payload = json.loads(FIXTURE.read_text())
    return parse_series(payload, "V39079")


def test_parse_sorts_skips_blanks_and_keeps_metadata():
    series = _series()
    assert series.label == "Target for the overnight rate"
    assert series.unit == "Percent"
    assert series.terms_url == "https://www.bankofcanada.ca/terms/"
    assert [item.date.isoformat() for item in series.observations] == [
        "2024-06-05",
        "2024-06-06",
        "2024-07-24",
        "2024-07-25",
        "2024-07-26",
        "2024-12-11",
        "2024-12-12",
    ]
    assert series.observations[0].rate == Decimal("4.75")


def test_summary_collapses_unchanged_days_into_decisions():
    summary = summarize(_series())
    assert [(point.date.isoformat(), str(point.rate), point.kind) for point in summary.points] == [
        ("2024-06-05", "4.75", "window_start"),
        ("2024-07-25", "4.50", "change"),
        ("2024-12-11", "3.25", "change"),
    ]
    assert summary.current.date == date(2024, 12, 12)
    assert summary.current.rate == Decimal("3.25")
    assert summary.previous is not None
    assert summary.previous.rate == Decimal("4.50")
    assert summary.change == Decimal("-1.25")
    assert summary.in_effect_since == date(2024, 12, 11)


def test_next_announcement_is_the_first_date_still_ahead():
    upcoming = next_announcement(date(2026, 12, 13))
    assert upcoming is not None
    assert upcoming.date == date(2027, 1, 27)
    assert upcoming.with_monetary_policy_report is True
    assert next_announcement(date(2027, 1, 27)).date == date(2027, 1, 27)
    assert next_announcement(date(2028, 1, 1)) is None


def test_latest_quotes_keep_each_series_own_date():
    payload = {
        "observations": [
            {"d": "2026-12-11", "FXUSDCAD": {"v": "1.4371"}, "AVG.INTWO": {"v": ""}},
            {"d": "2026-12-04", "AVG.INTWO": {"v": "2.5100"}, "BD.CDN.2YR.DQ.YLD": {"v": "3.38"}},
            {"d": "2026-11-11", "V80691311": {"v": "4.70"}, "FXUSDCAD": {"v": "1.4000"}},
        ]
    }
    quotes = {item.key: item for item in latest_quotes(payload)}
    assert quotes["usd_cad"].date == date(2026, 12, 11)
    assert quotes["usd_cad"].value == Decimal("1.4371")
    assert quotes["usd_cad"].unit == "cad_per_usd"
    assert quotes["usd_cad"].series_id == "FXUSDCAD"
    assert quotes["prime"].date == date(2026, 11, 11)
    assert quotes["corra"].value == Decimal("2.5100")
    assert quotes["bond_2y"].label == "2-year"


def test_cpi_change_uses_the_same_month_a_year_earlier():
    payload = [
        {
            "status": "SUCCESS",
            "object": {
                "vectorDataPoint": [
                    {"refPer": "2025-10-01", "value": 165.3},
                    {"refPer": "2026-10-01", "value": 170.4},
                ]
            },
        }
    ]
    reading = parse_cpi(payload)
    assert reading.date == date(2026, 10, 1)
    assert reading.value == Decimal("170.4")
    assert reading.change_12m is not None
    assert round(reading.change_12m, 1) == Decimal("3.1")


def test_parse_rejects_an_empty_series():
    try:
        parse_series({"seriesDetail": {"V39079": {}}, "observations": []}, "V39079")
    except ValueError as exc:
        assert "no observations" in str(exc)
    else:
        raise AssertionError("expected ValueError")
