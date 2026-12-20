"""Tests for scripts/check_summary.py.

The script is the alert gate for both weekly_run.yml and watchdog.yml: it
MUST exit non-zero when summary.json does not exist (e.g. the run failed
and its folder was moved to data/failed/, or the look-ahead guard aborted
before the folder could be created).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT   = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_summary.py"


def _run(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True, text=True,
    )


def test_missing_file_exits_nonzero(tmp_path: Path) -> None:
    missing = tmp_path / "nope" / "summary.json"
    result = _run(missing)
    assert result.returncode != 0
    assert "missing" in (result.stderr + result.stdout).lower()


def test_all_ok_exits_zero(tmp_path: Path) -> None:
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["AAPL", "MSFT", "V", "JPM"]},
            "claude_noweb": {"status": "ok", "picks": ["AAPL", "HD",   "V", "JPM"]},
            "xgb":          {"status": "ok", "picks": ["GS",   "HD",   "BA", "CAT"]},
        }
    }))
    assert _run(path).returncode == 0


def test_non_ok_strategy_exits_nonzero(tmp_path: Path) -> None:
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "strategies": {
            "claude_web":   {"status": "fallback", "picks": None},
            "claude_noweb": {"status": "ok",       "picks": ["A","B","C","D"]},
            "xgb":          {"status": "ok",       "picks": ["E","F","G","H"]},
        }
    }))
    result = _run(path)
    assert result.returncode != 0
    assert "claude_web" in (result.stderr + result.stdout)


def test_empty_strategies_exits_nonzero(tmp_path: Path) -> None:
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({"strategies": {}}))
    assert _run(path).returncode != 0


def test_warnings_exit_nonzero(tmp_path: Path) -> None:
    """A green summary with package warnings must still alert."""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "warnings": [
            "Macro series fetch failed for: CPIAUCSL.",
            "Fundamentals fetch failed for 2 ticker(s): AAPL, MSFT.",
        ],
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["AAPL", "MSFT", "V", "JPM"]},
            "claude_noweb": {"status": "ok", "picks": ["AAPL", "HD",   "V", "JPM"]},
            "xgb":          {"status": "ok", "picks": ["GS",   "HD",   "BA", "CAT"]},
        },
    }))
    result = _run(path)
    assert result.returncode != 0
    assert "Macro series" in (result.stderr + result.stdout)


def test_no_warnings_field_ok(tmp_path: Path) -> None:
    """Summaries without a warnings field (older runs) stay OK if strategies are ok."""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["A","B","C","D"]},
            "claude_noweb": {"status": "ok", "picks": ["E","F","G","H"]},
            "xgb":          {"status": "ok", "picks": ["I","J","K","L"]},
        },
    }))
    assert _run(path).returncode == 0


def test_notes_do_not_alert(tmp_path: Path) -> None:
    """Informational notes are printed, not alerted."""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "notes": [
            "MRK: pe_trailing 136.02 equals last_close 136.02 (Yahoo trailingEps ≈ 1) – value nulled.",
        ],
        "warnings": [],
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["A","B","C","D"]},
            "claude_noweb": {"status": "ok", "picks": ["E","F","G","H"]},
            "xgb":          {"status": "ok", "picks": ["I","J","K","L"]},
        },
    }))
    result = _run(path)
    assert result.returncode == 0
    assert "MRK" in (result.stdout + result.stderr)


def test_legacy_null_in_warnings_reclassified(tmp_path: Path) -> None:
    """Pre-split summaries (2026-12-20) put null-and-note items in
    `warnings`. The script reclassifies them so the watchdog stays green."""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "warnings": [
            "MRK: pe_trailing 136.02 equals last_close 136.02 (Yahoo trailingEps ≈ 1) – value nulled.",
        ],
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["A","B","C","D"]},
            "claude_noweb": {"status": "ok", "picks": ["E","F","G","H"]},
            "xgb":          {"status": "ok", "picks": ["I","J","K","L"]},
        },
    }))
    result = _run(path)
    assert result.returncode == 0
    assert "MRK" in (result.stdout + result.stderr)


def test_mixed_warnings_alert_only_on_real_failures(tmp_path: Path) -> None:
    """A null-and-note sits next to a real fetch failure: still alerts,
    but only on the failure."""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "warnings": [
            "MRK: pe_trailing 136.02 equals last_close 136.02 – value nulled.",
            "Macro series fetch failed for: CPIAUCSL.",
        ],
        "strategies": {
            "claude_web":   {"status": "ok", "picks": ["A","B","C","D"]},
            "claude_noweb": {"status": "ok", "picks": ["E","F","G","H"]},
            "xgb":          {"status": "ok", "picks": ["I","J","K","L"]},
        },
    }))
    result = _run(path)
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "Macro series" in combined
    # The null-and-note line should be surfaced as a note, not counted
    # among the alerts.
    assert "1 package alert" in combined
