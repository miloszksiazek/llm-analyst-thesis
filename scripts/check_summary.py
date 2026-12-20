#!/usr/bin/env python3
"""Exit non-zero if a weekly summary.json is missing or has non-ok strategies.

Used by .github/workflows/weekly_run.yml (alert step) and watchdog.yml.

Severity model
--------------
Two package-level fields matter:

    summary["notes"]     – informational: a single field was nulled with
                           a data_note (e.g. P/E that collapses onto the
                           price, dividend yield outside the plausible
                           range, implied-shares drift). Printed; never
                           alerts.
    summary["warnings"]  – alerts: real data failures (fetch failed,
                           snapshot not written). Make the run red.

Backward compatibility
----------------------
Summaries written before this split put both buckets under "warnings".
This script reclassifies at read time: any "warnings" item that is
clearly an informational null (contains "nulled" and does not look
like a fetch failure) is treated as a note. That keeps the 2026-12-20
summary — the only one on disk when the split was introduced — green.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Substrings that mark a warning string as a real alert (not a null-and-note).
_ALERT_MARKERS = (
    "fetch failed",
    "not written",
    "unavailable",
)


def _is_alert(msg: str) -> bool:
    low = msg.lower()
    if any(m in low for m in _ALERT_MARKERS):
        return True
    # Null-and-note messages always end with "nulled." (or "nulled)"). If
    # the message says something was nulled and doesn't match a failure
    # marker, treat it as a note.
    if "nulled" in low:
        return False
    # Anything else that reached the warnings bucket is treated as an alert
    # to stay on the safe side.
    return True


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_summary.py path/to/summary.json", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"FAIL: {path} is missing", file=sys.stderr)
        return 1

    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"FAIL: {path} is not valid JSON: {exc}", file=sys.stderr)
        return 1

    strategies = summary.get("strategies") or {}
    if not strategies:
        print(f"FAIL: {path} has no strategies recorded", file=sys.stderr)
        return 1

    bad = {k: v.get("status") for k, v in strategies.items() if v.get("status") != "ok"}
    if bad:
        print(f"FAIL: non-ok strategies in {path}: {bad}", file=sys.stderr)
        return 1

    # Split warnings vs notes. Reclassify any null-and-note strings that
    # older runs wrote to "warnings" before the split landed.
    raw_warnings = list(summary.get("warnings") or [])
    raw_notes    = list(summary.get("notes") or [])
    alerts: list[str] = []
    notes:  list[str] = list(raw_notes)
    for w in raw_warnings:
        (alerts if _is_alert(w) else notes).append(w)

    if notes:
        print(f"notes: {len(notes)} informational item(s) in {path}:")
        for n in notes:
            print(f"  - {n}")

    if alerts:
        print(f"FAIL: {len(alerts)} package alert(s) in {path}:", file=sys.stderr)
        for a in alerts:
            print(f"  - {a}", file=sys.stderr)
        return 1

    print(f"OK: all strategies ok, no alerts in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
