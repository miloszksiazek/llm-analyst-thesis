"""Tests for scripts/decision_report.py.

The script must not call any API and must not write into data/weekly/.
It aggregates three agent runs into a per-variant Markdown report under
data/derived/<run_date>/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import decision_report as dr  # noqa: E402


def _mk_parsed(rank_order: list[str], picks: list[str], sources: list[dict]) -> dict:
    """Build a minimal parsed-response dict with a full 30-ticker ranking."""
    stocks = []
    for i, t in enumerate(rank_order, start=1):
        stocks.append(
            {
                "ticker": t,
                "rank": i,
                "score": 5 - (i - 1) // 3,
                "rationale": f"rationale for {t}",
                "key_factors": ["valuation"],
                "source_ids": ["PKG"] + ([sources[0]["id"]] if sources else []),
            }
        )
    return {
        "run_date": "2026-12-06",
        "as_of": "2026-12-04",
        "macro_view": {
            "summary": "test macro",
            "main_themes": ["fed_and_rates"],
            "favoured_sectors": ["Health Care"],
            "disfavoured_sectors": ["IT"],
            "source_ids": ["PKG"] + [s["id"] for s in sources],
        },
        "stocks": stocks,
        "picks": picks,
        "picks_rationale": "because tests",
        "sources": [{"id": "PKG", "type": "data_package", "title": "pkg"}] + sources,
        "data_issues": ["fake issue"],
    }


def _mk_aggregate(picks: list[str], tickers: list[str]) -> dict:
    stocks = []
    for i, t in enumerate(tickers, start=1):
        stocks.append(
            {
                "ticker": t,
                "mean_rank": float(i),
                "mean_score": 5.0 - (i - 1) / 5,
                "min_rank": i,
                "max_rank": i,
                "final_rank": i,
            }
        )
    return {
        "variant": "claude_web",
        "run_date": "2026-12-06",
        "as_of": "2026-12-04",
        "package_sha256": "abc123",
        "n_runs_requested": 3,
        "n_valid_runs": 3,
        "fallback_applied": False,
        "fallback_rule": None,
        "picks": picks,
        "stocks": stocks,
        "pairwise_spearman": [
            {"a": "run_1", "b": "run_2", "rho": 0.9},
            {"a": "run_1", "b": "run_3", "rho": 0.5},
            {"a": "run_2", "b": "run_3", "rho": 0.8},
        ],
        "runs": [],
        "total_cost_usd": 0.0,
    }


def _mk_variant_dir(base: Path, variant: str) -> None:
    tickers = [f"T{i:02d}" for i in range(1, 31)]
    picks = tickers[:4]
    web_src = {
        "id": "W1",
        "type": "web",
        "title": "A news item",
        "publisher": "CNBC",
        "url": "https://cnbc.test/a",
        "published_date": "2026-12-05",
    }
    vdir = base / variant
    for i in (1, 2, 3):
        rd = vdir / f"run_{i}"
        rd.mkdir(parents=True, exist_ok=True)
        rotated = tickers[i - 1 :] + tickers[: i - 1]
        parsed = _mk_parsed(rotated, picks, [web_src] if variant == "claude_web" else [])
        (rd / "attempt_01_parsed.json").write_text(
            json.dumps(parsed), encoding="utf-8"
        )
    (vdir / "aggregate.json").write_text(
        json.dumps(_mk_aggregate(picks, tickers)), encoding="utf-8"
    )


def test_spearman_identical_is_one() -> None:
    v = list(range(1, 31))
    assert dr._spearman(v, v) == pytest.approx(1.0)


def test_spearman_reversed_is_minus_one() -> None:
    a = list(range(1, 31))
    b = list(reversed(a))
    assert dr._spearman(a, b) == pytest.approx(-1.0)


def test_run_writes_both_variant_reports(tmp_path: Path) -> None:
    # Build a self-contained weekly tree.
    weekly = tmp_path / "data" / "weekly" / "2026-12-06"
    weekly.mkdir(parents=True)
    _mk_variant_dir(weekly, "claude_web")
    _mk_variant_dir(weekly, "claude_noweb")

    paths = dr.run("2026-12-06", root=tmp_path)

    assert len(paths) == 2
    out_dir = tmp_path / "data" / "derived" / "2026-12-06"
    assert (out_dir / "decision_report_claude_web.md").exists()
    assert (out_dir / "decision_report_claude_noweb.md").exists()

    md = (out_dir / "decision_report_claude_web.md").read_text(encoding="utf-8")
    # Header
    assert "# Decision report — claude_web — 2026-12-06" in md
    # Section headings
    for section in (
        "## 1. Aggregated ranking",
        "## 2. Picks and 3 lowest-ranked",
        "## 3. Macro view",
        "## 4. Pairwise Spearman",
        "## 5. Web sources",
    ):
        assert section in md, f"missing section: {section}"
    # Picks are marked and bottom-3 are included
    assert "**T01**" in md
    assert "T28" in md and "T29" in md and "T30" in md
    # Pairwise rho from fixture
    assert "0.9000" in md
    # Web source cited by the macro view is listed
    assert "cnbc.test" in md
    # data_issues surfaced
    assert "fake issue" in md


def test_run_never_writes_into_weekly(tmp_path: Path) -> None:
    weekly = tmp_path / "data" / "weekly" / "2026-12-06"
    weekly.mkdir(parents=True)
    _mk_variant_dir(weekly, "claude_web")
    _mk_variant_dir(weekly, "claude_noweb")

    # Snapshot every file + mtime under data/weekly/.
    before = {
        p.relative_to(weekly): p.stat().st_mtime_ns
        for p in weekly.rglob("*") if p.is_file()
    }
    dr.run("2026-12-06", root=tmp_path)
    after = {
        p.relative_to(weekly): p.stat().st_mtime_ns
        for p in weekly.rglob("*") if p.is_file()
    }
    assert before == after, "scripts/decision_report.py must not touch data/weekly/"


def test_missing_run_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        dr.run("2099-01-01", root=tmp_path)
