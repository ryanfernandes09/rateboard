import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.boc import parse_series, summarize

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


def test_parse_rejects_an_empty_series():
    try:
        parse_series({"seriesDetail": {"V39079": {}}, "observations": []}, "V39079")
    except ValueError as exc:
        assert "no observations" in str(exc)
    else:
        raise AssertionError("expected ValueError")
