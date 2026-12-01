"""`run_week` must refuse to rerun when data/weekly/<run_date>/ already
exists but is not fully `ok` across every strategy. Otherwise the fresh
(possibly correct) run lands in data/failed/<…>_duplicate/ while the
partial dir stays in place and is still what the orders flow reads.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipeline import weekly  # noqa: E402


def _write_summary(root: Path, run_date: str, statuses: dict[str, str]) -> None:
    d = root / "data" / "weekly" / run_date
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.json").write_text(json.dumps({
        "strategies": {k: {"status": v} for k, v in statuses.items()},
    }))


def test_all_ok_short_circuits_zero(tmp_path: Path, caplog) -> None:
    _write_summary(tmp_path, "2026-12-06", {"claude_web": "ok", "claude_noweb": "ok", "xgb": "ok"})
    caplog.set_level("INFO")
    rc = weekly.run_week(
        run_date=date(2026, 12, 6), mode="production", allow_late=False, root=tmp_path,
    )
    assert rc == 0
    # F13: must log the per-strategy statuses on the short-circuit
    assert "ok" in caplog.text.lower()
    assert "claude_web" in caplog.text


def test_incomplete_dir_refuses(tmp_path: Path, caplog) -> None:
    _write_summary(tmp_path, "2026-12-06",
                   {"claude_web": "ok", "claude_noweb": "fallback", "xgb": "ok"})
    caplog.set_level("ERROR")
    rc = weekly.run_week(
        run_date=date(2026, 12, 6), mode="production", allow_late=False, root=tmp_path,
    )
    assert rc == 2
    assert "already exists" in caplog.text.lower() or "refusing" in caplog.text.lower()
    # Neither data/scratch nor data/failed must have received a fresh run.
    assert not (tmp_path / "data" / "failed").exists() or not list((tmp_path / "data" / "failed").iterdir())
