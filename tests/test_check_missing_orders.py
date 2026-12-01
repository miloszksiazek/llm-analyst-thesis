"""Tests for scripts/check_missing_orders.py."""

from __future__ import annotations

import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from check_missing_orders import check  # noqa: E402


def _write_summary(run_dir: Path, strategies: list[str]) -> None:
    (run_dir / "summary.json").parent.mkdir(parents=True, exist_ok=True)
    (run_dir / "summary.json").write_text(json.dumps({
        "strategies": {s: {"status": "ok"} for s in strategies},
    }))


def _write_live(run_dir: Path, strategy: str) -> None:
    p = run_dir / "orders" / f"{strategy}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"strategy": strategy, "live": True,
                              "pending": False, "picks": []}))


def _write_pending(run_dir: Path, strategy: str) -> None:
    p = run_dir / "orders" / f"{strategy}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"strategy": strategy, "live": True,
                              "pending": True, "picks": []}))


CUTOFF = time(19, 15)


def test_all_present_returns_zero(tmp_path: Path) -> None:
    rd = tmp_path / "data" / "weekly" / "2027-01-10"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    for s in ("claude_web", "claude_noweb", "xgb"):
        _write_live(rd, s)
    # Monday 2027-01-11 at 19:30 UTC (after cutoff)
    now = datetime(2027, 1, 11, 19, 30, tzinfo=timezone.utc)
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 0
    assert "OK" in msg


def test_missing_strategy_alerts(tmp_path: Path) -> None:
    rd = tmp_path / "data" / "weekly" / "2027-01-10"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    _write_live(rd, "claude_web")
    _write_live(rd, "xgb")
    # claude_noweb missing
    now = datetime(2027, 1, 11, 19, 30, tzinfo=timezone.utc)
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 1
    assert "claude_noweb" in msg


def test_pending_counts_as_missing(tmp_path: Path) -> None:
    rd = tmp_path / "data" / "weekly" / "2027-01-10"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    _write_live(rd, "claude_web")
    _write_live(rd, "xgb")
    _write_pending(rd, "claude_noweb")  # pending, not complete
    now = datetime(2027, 1, 11, 19, 30, tzinfo=timezone.utc)
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 1
    assert "claude_noweb" in msg


def test_mlk_holiday_monday_does_not_alert(tmp_path: Path) -> None:
    """MLK Mon 2027-01-18 is a holiday. Entry session is Tue 2027-01-19.
    An alert fired on Monday evening (before the Tuesday open) must NOT
    scream — orders are correctly deferred to Tue."""
    rd = tmp_path / "data" / "weekly" / "2027-01-17"  # Sunday
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    # No live ledgers yet.
    now = datetime(2027, 1, 18, 19, 30, tzinfo=timezone.utc)  # MLK Monday 19:30 UTC
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 0, msg
    assert "not a trading day" in msg.lower() or "earlier" in msg.lower()


def test_tuesday_after_mlk_does_alert(tmp_path: Path) -> None:
    """Tuesday after MLK is the entry session. If no live ledger by cutoff → alert."""
    rd = tmp_path / "data" / "weekly" / "2027-01-17"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    now = datetime(2027, 1, 19, 19, 30, tzinfo=timezone.utc)  # Tue after MLK
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 1
    assert "claude_web" in msg
    assert "claude_noweb" in msg
    assert "xgb" in msg


def test_before_cutoff_returns_zero(tmp_path: Path) -> None:
    rd = tmp_path / "data" / "weekly" / "2027-01-10"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    # No live ledgers, but it's 18:00 UTC (before 19:15 cutoff)
    now = datetime(2027, 1, 11, 18, 0, tzinfo=timezone.utc)
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 0
    assert "too early" in msg.lower()


def test_weekend_returns_zero(tmp_path: Path) -> None:
    rd = tmp_path / "data" / "weekly" / "2027-01-10"
    _write_summary(rd, ["claude_web", "claude_noweb", "xgb"])
    now = datetime(2027, 1, 16, 19, 30, tzinfo=timezone.utc)  # Saturday
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 0
    assert "not a trading day" in msg.lower()


def test_no_weekly_dir_returns_zero(tmp_path: Path) -> None:
    now = datetime(2027, 1, 11, 19, 30, tzinfo=timezone.utc)
    rc, msg = check(now, CUTOFF, root=tmp_path)
    assert rc == 0
