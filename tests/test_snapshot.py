"""Tests for the weekly OHLCV snapshot reproducibility log."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from data.snapshot import load_snapshots, reconstruct_open


def _write_snap(run_dir: Path, rows: list[dict]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(run_dir / "prices_snapshot.csv", index=False)


def test_reconstruct_entry_and_exit_opens_for_one_week(tmp_path: Path) -> None:
    """Simulate the operational rhythm: the Monday-of-entry open appears in
    the snapshot of the Sunday AFTER the entry, and the Monday-of-exit open
    appears in the snapshot TWO Sundays after the entry.
    """
    weekly = tmp_path / "data" / "weekly"

    # Sunday 2026-12-06 snapshot: ends Fri 2026-12-04. Does not see entry 12-07.
    _write_snap(weekly / "2026-12-06", [
        {"date": "2026-12-04", "ticker": "AAPL", "open": 350.00,
         "high": 352.00, "low": 348.00, "close": 351.00, "volume": 100,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "2026-12-06T17:00:00+00:00"},
    ])
    # Sunday 2026-12-13 snapshot: includes Mon 2026-12-07 (entry). Not exit yet.
    _write_snap(weekly / "2026-12-13", [
        {"date": "2026-12-07", "ticker": "AAPL", "open": 352.10,
         "high": 354.00, "low": 351.00, "close": 353.00, "volume": 100,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "2026-12-13T17:00:00+00:00"},
        {"date": "2026-12-11", "ticker": "AAPL", "open": 355.00,
         "high": 356.00, "low": 354.00, "close": 355.50, "volume": 100,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "2026-12-13T17:00:00+00:00"},
    ])
    # Sunday 2026-12-20 snapshot: finally contains Mon 2026-12-14 (exit).
    _write_snap(weekly / "2026-12-20", [
        {"date": "2026-12-14", "ticker": "AAPL", "open": 357.25,
         "high": 358.00, "low": 356.00, "close": 357.80, "volume": 100,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "2026-12-20T17:00:00+00:00"},
    ])

    snaps = load_snapshots(weekly)

    entry_open = reconstruct_open(snaps, date(2026, 12, 7), "AAPL")
    exit_open = reconstruct_open(snaps, date(2026, 12, 14), "AAPL")
    assert entry_open == 352.10
    assert exit_open == 357.25

    # Week return matches the hand computation
    tr = exit_open / entry_open - 1
    assert abs(tr - 0.01462) < 1e-4


def test_later_snapshot_wins_on_overlap(tmp_path: Path) -> None:
    """If two snapshots disagree on a (date, ticker) row, the later run_date wins."""
    weekly = tmp_path / "data" / "weekly"
    _write_snap(weekly / "2026-12-13", [
        {"date": "2026-12-07", "ticker": "AAPL", "open": 100.00,
         "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "a"},
    ])
    _write_snap(weekly / "2026-12-27", [
        {"date": "2026-12-07", "ticker": "AAPL", "open": 101.00,  # corrected
         "high": 102.0, "low": 99.5, "close": 101.5, "volume": 10,
         "dividend": 0.0, "stock_split": 0.0, "source": "yahoo",
         "retrieved_at": "b"},
    ])
    snaps = load_snapshots(weekly)
    assert reconstruct_open(snaps, date(2026, 12, 7), "AAPL") == 101.00


def test_reconstruct_returns_none_for_unknown(tmp_path: Path) -> None:
    weekly = tmp_path / "data" / "weekly"
    snaps = load_snapshots(weekly)
    assert reconstruct_open(snaps, date(2026, 12, 7), "AAPL") is None
