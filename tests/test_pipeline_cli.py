"""`_parse_run_date(None)` must return the most-recent Sunday (today if Sunday),
matching the resolve step in weekly_run.yml. A Monday local run that forgets
`--run-date` should still operate on yesterday's Sunday — not on Monday.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipeline.weekly import _parse_run_date  # noqa: E402


def test_parse_run_date_explicit():
    assert _parse_run_date("2026-12-07") == date(2026, 12, 7)


def test_none_on_sunday_returns_same_day():
    assert _parse_run_date(None, today=date(2026, 12, 6)) == date(2026, 12, 6)


def test_none_on_monday_returns_previous_sunday():
    assert _parse_run_date(None, today=date(2026, 12, 7)) == date(2026, 12, 6)


def test_none_on_saturday_returns_previous_sunday():
    assert _parse_run_date(None, today=date(2026, 12, 12)) == date(2026, 12, 6)
