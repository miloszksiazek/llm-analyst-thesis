#!/usr/bin/env python3
"""Exit non-zero if today should have had orders filed by all three strategies
but at least one strategy's live ledger is missing.

Alert rule (all three must be true):

1.  Today is a NYSE trading day (not Sat/Sun, not a US market holiday).
2.  The ENTRY session of the most recent Sunday run has arrived (so the
    Monday open has passed and orders should have been placed). For a
    normal Sunday run this is the next trading session on-or-after Monday;
    for the holiday Mondays in the test window (MLK, Presidents, Memorial)
    the entry session is the Tuesday, so the check does NOT alert on the
    holiday Monday itself.
3.  It is on-or-after a given UTC wall-clock cutoff. The default cutoff is
    19:15 UTC (21:15 Europe/Warsaw in winter → 20:15 UTC during US DST =
    21:15 Warsaw, i.e. "21:15 Warsaw" is approximated by `--cutoff 19:15`
    year-round; the scheduler should fire in Warsaw local time so DST is
    tracked automatically).

If all three hold, the script inspects `data/weekly/<latest_sunday>/orders/`
and exits non-zero whenever at least one strategy's live ledger is missing.

Usage:
    python scripts/check_missing_orders.py [--now 2027-01-19T19:30:00Z] [--cutoff 19:15]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path

# Make `src/` importable when running from the repo root
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from data.calendar import first_session_on_or_after, last_session_before  # noqa: E402

STRATEGIES = ("claude_web", "claude_noweb", "xgb")


def _latest_sunday_dir(weekly: Path) -> Path | None:
    """Latest data/weekly/<Sunday>/ that is a real test week (not a
    snapshot-only archival pass). Skips weeks where
    `summary.json:snapshot_only` is true — those have no strategies and
    must not raise a missing-orders alert.
    """
    if not weekly.exists():
        return None
    for p in sorted(weekly.iterdir(), reverse=True):
        try:
            date.fromisoformat(p.name)
        except ValueError:
            continue
        summary_path = p / "summary.json"
        if not summary_path.exists():
            continue
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if summary.get("snapshot_only"):
            continue
        return p
    return None


def _is_live_ledger(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    return bool(rec.get("live", False)) and not bool(rec.get("pending", False))


def check(now_utc: datetime, cutoff: time, root: Path = ROOT) -> tuple[int, str]:
    weekly = root / "data" / "weekly"
    sunday_dir = _latest_sunday_dir(weekly)
    if sunday_dir is None:
        return 0, "No weekly dir to check."
    sunday = date.fromisoformat(sunday_dir.name)

    # The ENTRY session for this Sunday run.
    entry = first_session_on_or_after(sunday + __import__("datetime").timedelta(days=1))
    today = now_utc.date()

    if today < entry:
        return 0, (
            f"Entry session for {sunday} is {entry}; today ({today}) is earlier "
            f"— orders not yet due."
        )

    # Is today a trading day? (Technically we only need entry to have passed;
    # but if today is a weekend/holiday there is no action possible.)
    try:
        today_session = last_session_before(today + __import__("datetime").timedelta(days=1))
    except RuntimeError:
        return 0, f"Today ({today}) is not a trading day."
    if today_session != today:
        return 0, f"Today ({today}) is not a trading day (last session was {today_session})."

    # Cutoff: scheduled as 21:15 Europe/Warsaw; checked against wall-clock UTC.
    if now_utc.time() < cutoff:
        return 0, (
            f"Too early to alert: now={now_utc.time().isoformat()} UTC < "
            f"cutoff={cutoff.isoformat()} UTC."
        )

    missing = []
    for strat in STRATEGIES:
        p = sunday_dir / "orders" / f"{strat}.json"
        if not _is_live_ledger(p):
            missing.append(strat)
    if missing:
        return 1, (
            f"ALERT: {len(missing)}/3 strategies missing a live orders ledger "
            f"for {sunday} after cutoff: {missing}. Check the monday_orders "
            f"workflow."
        )
    return 0, f"OK: all three strategies have live ledgers for {sunday}."


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", default=None,
                    help="Override current UTC time (ISO8601). For testing.")
    ap.add_argument("--cutoff", default="19:15",
                    help="HH:MM UTC cutoff; alerts fire only at-or-after this time. "
                         "Default 19:15 UTC ≈ 21:15 Europe/Warsaw winter. "
                         "The external scheduler should fire in Warsaw local "
                         "time so DST tracks automatically.")
    args = ap.parse_args()

    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        now = now.astimezone(timezone.utc)
    else:
        now = datetime.now(timezone.utc)

    hh, mm = args.cutoff.split(":")
    cutoff = time(int(hh), int(mm))

    rc, msg = check(now, cutoff)
    print(msg, file=sys.stderr if rc else sys.stdout)
    return rc


if __name__ == "__main__":
    sys.exit(main())
