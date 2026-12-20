"""The weekly pipeline must auto-force snapshot-only mode for any
run_date strictly after `config/settings.yaml:test_end`, regardless of
workflow inputs.

Also verifies:
  * run_date == test_end → full run (not snapshot-only).
  * monday_orders / check_missing_orders ignore snapshot-only weeks.
  * Ledger and IC exclude run_dates strictly after test_end.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timezone
from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from pipeline import weekly  # noqa: E402
from portfolio import load_test_end, load_test_start  # noqa: E402
from portfolio.returns import build_weekly_returns  # noqa: E402
from portfolio.ledger import run_strategy  # noqa: E402
from portfolio.ic import weekly_rank_ic, ranking_from_order  # noqa: E402


# ── config invariants ───────────────────────────────────────────────────────

def test_test_end_is_2027_06_13():
    assert load_test_end() == date(2027, 6, 13)


def test_test_start_still_2026_12_06():
    assert load_test_start() == date(2026, 12, 6)


# ── run_week auto-forces snapshot_only after test_end ───────────────────────

def _stub_snapshot(monkeypatch):
    def fake_snapshot(run_date, out_dir):
        pkg = Path(out_dir) / str(run_date)
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "prices_snapshot.csv").write_text(
            "date,ticker,open,high,low,close,volume,dividend,stock_split,source,retrieved_at\n",
            encoding="utf-8",
        )
    monkeypatch.setattr(weekly, "write_snapshot", fake_snapshot)
    monkeypatch.setattr(weekly, "is_past_next_open", lambda rd, now_utc=None: False)


def test_post_test_run_forces_snapshot_only(tmp_path, monkeypatch):
    """run_date 2027-06-20 is AFTER test_end → must auto-switch to
    snapshot-only even though the caller passed snapshot_only=False."""
    def must_not_call(*a, **k):
        raise AssertionError("agent / xgb / package must not run after test_end")
    monkeypatch.setattr(weekly, "_step_package", must_not_call)
    monkeypatch.setattr(weekly, "_step_agent", must_not_call)
    monkeypatch.setattr(weekly, "_step_xgb", must_not_call)
    _stub_snapshot(monkeypatch)

    rc = weekly.run_week(
        run_date=date(2027, 6, 20), mode="production", allow_late=False,
        root=tmp_path, snapshot_only=False,  # workflow says full but code overrides
    )
    assert rc == 0
    dest = tmp_path / "data" / "weekly" / "2027-06-20"
    summary = json.loads((dest / "summary.json").read_text())
    assert summary["snapshot_only"] is True
    assert summary["strategies"] == {}


def test_last_test_sunday_is_full_run(tmp_path, monkeypatch):
    """run_date 2027-06-13 is the LAST test run_date → must run the full
    pipeline (not snapshot-only)."""
    called = {"package": 0, "agent": 0, "xgb": 0}
    def ok_package(run_date, pkg_root):
        called["package"] += 1
        pkg_dir = Path(pkg_root) / str(run_date)
        pkg_dir.mkdir(parents=True, exist_ok=True)
        pkg = pkg_dir / "package.json"
        pkg.write_text("{}", encoding="utf-8")
        (pkg_dir / "package.sha256").write_text("deadbeef", encoding="utf-8")
        (pkg_dir / "package_meta.json").write_text(
            json.dumps({"sanity_notes": [], "sanity_alerts": [],
                        "price_source": "yahoo"}),
            encoding="utf-8",
        )
        return pkg, [], [], "deadbeef", "yahoo"
    def ok_agent(variant, pkg, run_date, out_dir):
        called["agent"] += 1
        return {"picks": ["A", "B", "C", "D"], "n_valid_runs": 3,
                "n_runs": 3, "total_cost_usd": 1.0, "fallback_applied": False}
    def ok_xgb(pkg, out_dir, run_date=None):
        called["xgb"] += 1
        return {"model_path": "m", "picks": ["A", "B", "C", "D"]}

    monkeypatch.setattr(weekly, "_step_package", ok_package)
    monkeypatch.setattr(weekly, "_step_agent", ok_agent)
    monkeypatch.setattr(weekly, "_step_xgb", ok_xgb)
    _stub_snapshot(monkeypatch)

    rc = weekly.run_week(
        run_date=date(2027, 6, 13), mode="production", allow_late=False,
        root=tmp_path, snapshot_only=False,
    )
    assert rc == 0
    assert called["package"] == 1
    assert called["agent"] == 2  # web + noweb
    assert called["xgb"] == 1
    dest = tmp_path / "data" / "weekly" / "2027-06-13"
    summary = json.loads((dest / "summary.json").read_text())
    assert summary.get("snapshot_only") is not True
    assert "strategies" in summary and summary["strategies"]


# ── monday_orders ignores snapshot-only weeks ───────────────────────────────

def test_broker_needs_work_false_for_snapshot_only(tmp_path):
    """A snapshot-only week has no strategies — _needs_work must say False
    so the broker job doesn't try to submit anything."""
    from broker.orders import _needs_work
    run_dir = tmp_path / "2027-06-27"
    run_dir.mkdir(parents=True)
    summary = {"snapshot_only": True, "strategies": {}}
    assert _needs_work(run_dir, summary) is False


def test_latest_incomplete_skips_snapshot_only_weeks(tmp_path, monkeypatch):
    """_latest_incomplete_run_dir must skip post-test snapshot-only weeks
    even though those weeks' summaries are missing live ledgers."""
    import broker.orders as orders_module
    monkeypatch.setattr(orders_module, "_WEEKLY", tmp_path)

    # Real test week that is fully submitted
    live_dir = tmp_path / "2027-06-13"
    (live_dir / "orders").mkdir(parents=True)
    (live_dir / "summary.json").write_text(json.dumps({
        "strategies": {s: {"status": "ok"} for s in ("claude_web", "claude_noweb", "xgb")},
    }))
    for s in ("claude_web", "claude_noweb", "xgb"):
        (live_dir / "orders" / f"{s}.json").write_text(json.dumps({
            "strategy": s, "live": True, "pending": False, "picks": [],
        }))

    # Later snapshot-only dir (post-test)
    snap_dir = tmp_path / "2027-06-20"
    snap_dir.mkdir()
    (snap_dir / "summary.json").write_text(json.dumps({
        "snapshot_only": True, "strategies": {},
    }))

    # Must return None (nothing left to do), not the snapshot-only dir.
    assert orders_module._latest_incomplete_run_dir() is None


# ── check_missing_orders ignores snapshot-only weeks ────────────────────────

def test_missing_orders_ignores_snapshot_only_weeks(tmp_path):
    """The 21:15 Warsaw alert must stay silent on post-test Mondays
    because the only "latest" weekly dir is snapshot-only."""
    from check_missing_orders import check

    # Snapshot-only week is the latest available dir.
    snap = tmp_path / "data" / "weekly" / "2027-06-27"
    snap.mkdir(parents=True)
    (snap / "summary.json").write_text(json.dumps({
        "snapshot_only": True, "strategies": {},
    }))
    # Real last-test week is already fully submitted.
    live = tmp_path / "data" / "weekly" / "2027-06-13"
    (live / "orders").mkdir(parents=True)
    (live / "summary.json").write_text(json.dumps({
        "strategies": {s: {"status": "ok"} for s in ("claude_web", "claude_noweb", "xgb")},
    }))
    for s in ("claude_web", "claude_noweb", "xgb"):
        (live / "orders" / f"{s}.json").write_text(json.dumps({
            "strategy": s, "live": True, "pending": False, "picks": [],
        }))

    # Monday 2027-06-28 at 19:30 UTC — well after cutoff
    now = datetime(2027, 6, 28, 19, 30, tzinfo=timezone.utc)
    rc, msg = check(now, time(19, 15), root=tmp_path)
    assert rc == 0, msg


# ── ledger excludes run_dates after test_end ────────────────────────────────

def _synthetic_prices_and_divs():
    # Mondays: 2027-06-07, 2027-06-14, 2027-06-21, 2027-06-28, 2027-07-05
    # 2027-06-19 is a Saturday, Juneteenth observed is Fri 2027-06-18 but let's
    # focus on the end of month. For this test we only need opens on Mondays.
    dates = pd.bdate_range("2027-06-01", "2027-07-05")
    opens = pd.DataFrame({"AAPL": range(100, 100 + len(dates)),
                          "DIA":  range(400, 400 + len(dates))},
                         index=dates, dtype=float)
    divs = pd.DataFrame(columns=["AAPL", "DIA"])
    return opens, divs


def test_ledger_excludes_run_dates_after_test_end():
    opens, divs = _synthetic_prices_and_divs()
    # Mondays through 2027-06-28 so the schedule can see entries after test_end
    mondays = [date(2027, 6, 7), date(2027, 6, 14), date(2027, 6, 21), date(2027, 6, 28)]
    wr = build_weekly_returns(mondays=mondays, opens=opens, dividends=divs,
                              tickers=["AAPL"])

    # run_date for each monday = monday - 1 day:
    # monday 2027-06-07 → run_date 2027-06-06 (pilot… actually between test_start
    # 2026-12-06 and test_end 2027-06-13 → in test).
    # monday 2027-06-14 → run_date 2027-06-13 (test_end — INCLUDED)
    # monday 2027-06-21 → run_date 2027-06-20 (AFTER test_end — EXCLUDED)
    # monday 2027-06-28 → run_date 2027-06-27 (AFTER test_end — EXCLUDED)
    picks = {pd.Timestamp(m): ["AAPL"] for m in mondays}
    res = run_strategy("test", picks, wr, start_value=100_000.0)

    entry_dates = [w.entry_date for w in res.weeks]
    # Expected: Mondays 2027-06-07 and 2027-06-14 only. 2027-06-21 and -28
    # are post-test.
    assert pd.Timestamp("2027-06-07") in entry_dates
    assert pd.Timestamp("2027-06-14") in entry_dates
    assert pd.Timestamp("2027-06-21") not in entry_dates
    assert pd.Timestamp("2027-06-28") not in entry_dates


def test_ic_excludes_run_dates_after_test_end():
    # entry 2027-06-14 is the last test week (run_date 2027-06-13).
    # entry 2027-06-21 is the post-test week (run_date 2027-06-20).
    r14 = ranking_from_order(["A", "B", "C"])
    r21 = ranking_from_order(["C", "B", "A"])  # whatever; should be excluded
    returns = pd.DataFrame(
        {"A": [1.0, 2.0], "B": [2.0, 1.0], "C": [3.0, 3.0]},
        index=pd.DatetimeIndex(["2027-06-14", "2027-06-21"]),
    )
    rankings = {pd.Timestamp("2027-06-14"): r14,
                pd.Timestamp("2027-06-21"): r21}
    ics = weekly_rank_ic(rankings, returns)
    assert pd.Timestamp("2027-06-14") in ics.index
    assert pd.Timestamp("2027-06-21") not in ics.index
