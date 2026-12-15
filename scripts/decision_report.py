#!/usr/bin/env python3
"""Build a per-variant decision report for a weekly run.

Reads data/weekly/<run_date>/<variant>/{run_1,run_2,run_3}/attempt_*_parsed.json
and aggregate.json, writes a Markdown report to
data/derived/<run_date>/decision_report_<variant>.md.

Does not call any API. Does not write into data/weekly/.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/decision_report.py <run_date>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("claude_web", "claude_noweb")


# ── Loading ──────────────────────────────────────────────────────────────────

def _load_parsed(run_dir: Path) -> dict[str, Any]:
    parsed = sorted(run_dir.glob("attempt_*_parsed.json"))
    if not parsed:
        raise FileNotFoundError(f"No parsed response in {run_dir}")
    return json.loads(parsed[-1].read_text(encoding="utf-8"))


def _load_variant(run_date: str, variant: str, root: Path = _ROOT) -> tuple[dict, list[dict]]:
    base = root / "data" / "weekly" / run_date / variant
    agg = json.loads((base / "aggregate.json").read_text(encoding="utf-8"))
    runs: list[dict] = []
    for i in (1, 2, 3):
        run_dir = base / f"run_{i}"
        if not run_dir.exists():
            raise FileNotFoundError(f"Missing run directory: {run_dir}")
        runs.append(_load_parsed(run_dir))
    return agg, runs


# ── Spearman (ranks are 1..30 unique, so Pearson on ranks) ───────────────────

def _spearman(a: list[int], b: list[int]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("vectors must have the same non-zero length")
    n = len(a)
    ma = sum(a) / n
    mb = sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    if da == 0 or db == 0:
        return 0.0
    return num / (da * db)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _stocks_by_ticker(run: dict) -> dict[str, dict]:
    return {s["ticker"]: s for s in run["stocks"]}


def _sources_by_id(run: dict) -> dict[str, dict]:
    return {s["id"]: s for s in (run.get("sources") or [])}


def _as_list(x: Any) -> list:
    if x is None:
        return []
    if isinstance(x, list):
        return x
    return [x]


def _fmt_sources(ids: list[str], src_map: dict[str, dict]) -> str:
    parts = []
    for sid in ids:
        src = src_map.get(sid)
        if not src:
            parts.append(sid)
            continue
        if src.get("type") == "web":
            parts.append(
                f"{sid} ({src.get('publisher') or '?'}, {src.get('published_date') or '?'})"
            )
        else:
            parts.append(f"{sid} ({src.get('type') or '?'})")
    return ", ".join(parts) if parts else "(none)"


def _md_escape(s: str) -> str:
    if s is None:
        return ""
    return str(s).replace("|", "\\|").replace("\n", " ").strip()


# ── Rendering ────────────────────────────────────────────────────────────────

def _render_header(variant: str, run_date: str, agg: dict) -> list[str]:
    lines = [f"# Decision report — {variant} — {run_date}", ""]
    lines.append(f"- As of: `{agg.get('as_of')}`")
    lines.append(f"- Package SHA-256: `{agg.get('package_sha256')}`")
    lines.append(
        f"- Valid runs: {agg.get('n_valid_runs')}/{agg.get('n_runs_requested')}"
    )
    lines.append(f"- Fallback applied: {agg.get('fallback_applied')}")
    lines.append(f"- Final picks: {', '.join(agg.get('picks') or [])}")
    lines.append("")
    return lines


def _render_ranking(agg: dict) -> list[str]:
    picks = set(agg.get("picks") or [])
    lines = ["## 1. Aggregated ranking (1–30)", ""]
    lines.append("| rank | ticker | mean_rank | mean_score | min_rank | max_rank | pick |")
    lines.append("|-----:|:-------|----------:|-----------:|---------:|---------:|:----:|")
    rows = sorted(agg["stocks"], key=lambda s: s["final_rank"])
    for s in rows:
        pick_mark = "**✓**" if s["ticker"] in picks else ""
        lines.append(
            f"| {s['final_rank']} | "
            f"{'**' + s['ticker'] + '**' if s['ticker'] in picks else s['ticker']} | "
            f"{s['mean_rank']:.2f} | {s['mean_score']:.2f} | "
            f"{s['min_rank']} | {s['max_rank']} | {pick_mark} |"
        )
    lines.append("")
    return lines


def _render_ticker_block(
    ticker: str, final_rank: int, kind: str, runs: list[dict]
) -> list[str]:
    tag = "PICK" if kind == "pick" else "BOTTOM"
    lines = [f"### {ticker} — final rank {final_rank} — {tag}", ""]
    for i, run in enumerate(runs, start=1):
        s = _stocks_by_ticker(run).get(ticker)
        if s is None:
            lines.append(f"- **run_{i}**: ticker not found")
            continue
        src_map = _sources_by_id(run)
        factors = ", ".join(_as_list(s.get("key_factors")))
        src_ids = _as_list(s.get("source_ids"))
        rationale = _md_escape(s.get("rationale") or "")
        lines.append(
            f"- **run_{i}** — rank {s.get('rank')}, score {s.get('score')}"
        )
        lines.append(f"    - key_factors: {factors or '(none)'}")
        lines.append(f"    - sources: {_fmt_sources(src_ids, src_map)}")
        lines.append(f"    - rationale: {rationale}")
    lines.append("")
    return lines


def _render_focus(agg: dict, runs: list[dict]) -> list[str]:
    picks = list(agg.get("picks") or [])
    rows = sorted(agg["stocks"], key=lambda s: s["final_rank"])
    bottom = [s["ticker"] for s in rows[-3:]]
    rank_by_ticker = {s["ticker"]: s["final_rank"] for s in rows}

    lines = ["## 2. Picks and 3 lowest-ranked stocks (side by side)", ""]
    for t in picks:
        lines.extend(_render_ticker_block(t, rank_by_ticker.get(t, -1), "pick", runs))
    for t in bottom:
        lines.extend(_render_ticker_block(t, rank_by_ticker.get(t, -1), "bottom", runs))
    return lines


def _render_macro(runs: list[dict]) -> list[str]:
    lines = ["## 3. Macro view and main themes", ""]
    for i, run in enumerate(runs, start=1):
        mv = run.get("macro_view") or {}
        themes = ", ".join(_as_list(mv.get("main_themes"))) or "(none)"
        summary = _md_escape(mv.get("summary") or "")
        lines.append(f"### run_{i}")
        lines.append(f"- main_themes: {themes}")
        favoured = ", ".join(_as_list(mv.get("favoured_sectors"))) or "(none)"
        disfavoured = ", ".join(_as_list(mv.get("disfavoured_sectors"))) or "(none)"
        lines.append(f"- favoured_sectors: {favoured}")
        lines.append(f"- disfavoured_sectors: {disfavoured}")
        lines.append(f"- summary: {summary}")
        lines.append("")
    return lines


def _render_spearman(agg: dict, runs: list[dict]) -> list[str]:
    lines = ["## 4. Pairwise Spearman between runs", ""]
    pw = agg.get("pairwise_spearman") or []
    lines.append("| pair | rho |")
    lines.append("|:-----|----:|")
    for row in pw:
        lines.append(f"| {row['a']} ↔ {row['b']} | {row['rho']:.4f} |")
    lines.append("")

    final_rank = {s["ticker"]: s["final_rank"] for s in agg["stocks"]}
    tickers_sorted = sorted(final_rank)
    final_vec = [final_rank[t] for t in tickers_sorted]

    lines.append("### Rank correlation of each run vs. aggregate ranking")
    lines.append("")
    lines.append("| run | rho vs aggregate |")
    lines.append("|:----|-----------------:|")
    scores: dict[str, float] = {}
    for i, run in enumerate(runs, start=1):
        rbt = {s["ticker"]: s["rank"] for s in run["stocks"]}
        run_vec = [rbt[t] for t in tickers_sorted]
        rho = _spearman(run_vec, final_vec)
        scores[f"run_{i}"] = rho
        lines.append(f"| run_{i} | {rho:.4f} |")
    worst = min(scores, key=scores.get) if scores else None
    if worst is not None:
        lines.append("")
        lines.append(
            f"**Least correlated with the aggregate:** {worst} "
            f"(rho = {scores[worst]:.4f})."
        )
    lines.append("")
    return lines


def _render_sources(agg: dict, runs: list[dict]) -> list[str]:
    picks = set(agg.get("picks") or [])
    lines = ["## 5. Web sources used by picks and macro view, plus data_issues", ""]
    for i, run in enumerate(runs, start=1):
        src_map = _sources_by_id(run)
        used_ids: set[str] = set()
        mv = run.get("macro_view") or {}
        used_ids.update(_as_list(mv.get("source_ids")))
        for s in run["stocks"]:
            if s["ticker"] in picks:
                used_ids.update(_as_list(s.get("source_ids")))

        web_rows = [
            src_map[sid]
            for sid in sorted(used_ids)
            if sid in src_map and src_map[sid].get("type") == "web"
        ]
        lines.append(f"### run_{i}")
        if web_rows:
            lines.append("")
            lines.append("| id | title | publisher | date | url |")
            lines.append("|:---|:------|:----------|:-----|:----|")
            for src in web_rows:
                lines.append(
                    "| "
                    + _md_escape(src.get("id"))
                    + " | "
                    + _md_escape(src.get("title"))
                    + " | "
                    + _md_escape(src.get("publisher"))
                    + " | "
                    + _md_escape(src.get("published_date"))
                    + " | "
                    + _md_escape(src.get("url"))
                    + " |"
                )
        else:
            lines.append("")
            lines.append("_No web sources cited by picks or macro view._")
        lines.append("")

        issues = _as_list(run.get("data_issues"))
        if issues:
            lines.append("**data_issues**")
            for it in issues:
                lines.append(f"- {_md_escape(it)}")
        else:
            lines.append("_No data_issues reported._")
        lines.append("")
    return lines


def render_report(run_date: str, variant: str, agg: dict, runs: list[dict]) -> str:
    out: list[str] = []
    out += _render_header(variant, run_date, agg)
    out += _render_ranking(agg)
    out += _render_focus(agg, runs)
    out += _render_macro(runs)
    out += _render_spearman(agg, runs)
    out += _render_sources(agg, runs)
    return "\n".join(out).rstrip() + "\n"


# ── Entry point ──────────────────────────────────────────────────────────────

def run(run_date: str, root: Path = _ROOT) -> list[Path]:
    out_dir = root / "data" / "derived" / run_date
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for variant in VARIANTS:
        agg, runs = _load_variant(run_date, variant, root=root)
        md = render_report(run_date, variant, agg, runs)
        path = out_dir / f"decision_report_{variant}.md"
        path.write_text(md, encoding="utf-8")
        written.append(path)
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_date", help="YYYY-MM-DD, must match data/weekly/<run_date>/")
    args = ap.parse_args()
    paths = run(args.run_date)
    for p in paths:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
