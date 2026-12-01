"""`run_week(..., snapshot_only=True)` must write only prices_snapshot.csv.
It must never call the agent variants or the XGBoost step, and the
result must land in data/weekly/<run_date>/ (not data/failed/).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipeline import weekly  # noqa: E402


def test_snapshot_only_skips_agents_xgb_and_package(tmp_path, monkeypatch):
    # Guards: any call into agents, XGB, or the package step would fail the test.
    def must_not_call(*args, **kwargs):
        raise AssertionError(f"forbidden call in snapshot_only: args={args}, kwargs={kwargs}")

    monkeypatch.setattr(weekly, "_step_package", must_not_call)
    monkeypatch.setattr(weekly, "_step_agent", must_not_call)
    monkeypatch.setattr(weekly, "_step_xgb", must_not_call)

    # Stub the snapshot step to avoid the network.
    def fake_write_snapshot(run_date, out_dir):
        pkg = Path(out_dir) / str(run_date)
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "prices_snapshot.csv").write_text(
            "date,ticker,open,high,low,close,volume,dividend,stock_split,source,retrieved_at\n"
            "2027-07-02,AAPL,100,101,99,100.5,1000,0,0,yahoo,2027-07-04T17:00:00+00:00\n",
            encoding="utf-8",
        )
    monkeypatch.setattr(weekly, "write_snapshot", fake_write_snapshot)
    # Pretend we're not past the Monday open regardless of wall clock.
    monkeypatch.setattr(weekly, "is_past_next_open", lambda rd, now_utc=None: False)

    rc = weekly.run_week(
        run_date=date(2027, 7, 4), mode="production", allow_late=False,
        root=tmp_path, snapshot_only=True,
    )
    assert rc == 0

    dest = tmp_path / "data" / "weekly" / "2027-07-04"
    assert dest.is_dir()
    assert (dest / "prices_snapshot.csv").exists()
    summary = json.loads((dest / "summary.json").read_text())
    assert summary["snapshot_only"] is True
    assert summary["strategies"] == {}
    # No failed directory
    assert not (tmp_path / "data" / "failed").exists() or not list((tmp_path / "data" / "failed").iterdir())


def test_snapshot_only_fails_if_snapshot_fails(tmp_path, monkeypatch):
    def boom(*a, **k): raise RuntimeError("snapshot stubbed-fail")
    monkeypatch.setattr(weekly, "_step_package", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    monkeypatch.setattr(weekly, "_step_agent",  lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    monkeypatch.setattr(weekly, "_step_xgb",    lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    monkeypatch.setattr(weekly, "write_snapshot", boom)
    monkeypatch.setattr(weekly, "is_past_next_open", lambda rd, now_utc=None: False)

    rc = weekly.run_week(
        run_date=date(2027, 7, 4), mode="production", allow_late=False,
        root=tmp_path, snapshot_only=True,
    )
    assert rc == 1
    # Result lands in data/failed/<run_date>_<stamp>/
    failed = tmp_path / "data" / "failed"
    assert failed.is_dir()
    assert any(p.name.startswith("2027-07-04_") for p in failed.iterdir())
    assert not (tmp_path / "data" / "weekly" / "2027-07-04").exists()
