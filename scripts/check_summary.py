#!/usr/bin/env python3
"""Exit non-zero if a weekly summary.json is missing or has non-ok strategies.

Used by .github/workflows/weekly_run.yml (alert step) and watchdog.yml.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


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

    # Any sanity warning surfaced by the package build (macro/earnings/
    # fundamentals fetch failures, out-of-range P/E, implied-shares drift,
    # etc.) should alert the operator. The data landed on disk but has
    # known gaps the agent did NOT get to warn us about explicitly.
    warnings = summary.get("warnings") or []
    if warnings:
        print(f"FAIL: {len(warnings)} package warning(s) in {path}:", file=sys.stderr)
        for w in warnings:
            print(f"  - {w}", file=sys.stderr)
        return 1

    print(f"OK: all strategies ok, no warnings in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
