"""
Weekly pipeline entry point.

Usage:
    PYTHONPATH=src python -m pipeline.weekly \
        --run-date 2026-11-22 [--mode production|test] [--allow-late]

For a given `run_date`:
    1. Build the data package → package.json (+ meta, sha256).
    2. Run claude_web and claude_noweb in parallel (n_runs from
       config/settings.yaml, default 3; effort=high).
    3. Produce the XGBoost ranking from the saved provisional/frozen model.
    4. Write summary.json: picks per strategy, costs, validation status,
       package SHA-256, data notes (informational) and data warnings
       (alerts that must make the run red).

Atomicity
---------
All artifacts are written to a temporary directory. On full success the
directory is moved to data/weekly/<run_date>/. If any step failed, it is
moved to data/failed/<run_date>_<UTC timestamp>/ instead, so re-runs of
the same run_date remain possible.

Guards
------
* Refuses to run if data/weekly/<run_date>/ already exists and every
  strategy there is 'ok' – exits 0 with a short log line.
* Refuses to run after the first NYSE open on-or-after `run_date` unless
  --allow-late is passed. When overridden, summary.json records
  "late_run": true.

Modes
-----
* production (default) – outputs land in data/weekly/ or data/failed/.
* test                – outputs always land in
                        data/test_runs/<run_date>_<UTC timestamp>/
                        and NEVER in data/weekly/.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(_ROOT / "src"))

from agent.run         import run_variant, VARIANTS
from data.calendar     import is_past_next_open
from data.package      import build_package, verify_package
from data.snapshot     import write_snapshot
from portfolio         import load_test_start, load_test_end
from xgb.features      import load_bundle, FEATURE_COLS, build_asof
from xgb.fetch_history import fetch as fetch_history
from xgb.predict       import load_model, rank as xgb_rank

import hashlib

logger = logging.getLogger(__name__)

_PROVISIONAL_MODEL = _ROOT / "models" / "xgb_provisional.json"
_FROZEN_MODEL      = _ROOT / "models" / "xgb_frozen.json"


class FrozenModelMissingError(RuntimeError):
    """Raised when run_date >= test_start but models/xgb_frozen.json is
    absent. Falling back to the provisional model silently would ship a
    different model to Alpaca; we fail the pipeline instead."""


class FrozenModelHashMismatchError(RuntimeError):
    """Raised when the frozen model file on disk has a different SHA-256
    than the hash recorded in its meta.json. Prevents an accidental
    (or malicious) swap from reaching the Monday rebalance."""


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=_ROOT
        ).decode().strip()
    except Exception:
        return None


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _pick_model(run_date: date | None = None) -> Path:
    """Return the model to use. Frozen wins if present.

    If `run_date` is on-or-after `settings.test_start` and the frozen
    model is missing, raise FrozenModelMissingError — refuse to fall
    back to the provisional model, which would silently ship a
    different model to live Alpaca.
    """
    if _FROZEN_MODEL.exists():
        return _FROZEN_MODEL
    if run_date is not None:
        try:
            test_start = load_test_start()
        except Exception:
            test_start = None
        if test_start is not None and run_date >= test_start:
            raise FrozenModelMissingError(
                f"run_date {run_date} is on-or-after test_start "
                f"{test_start} but {_FROZEN_MODEL} is missing. "
                f"Refusing to fall back to the provisional model — "
                f"train and commit the frozen model first."
            )
    if _PROVISIONAL_MODEL.exists():
        return _PROVISIONAL_MODEL
    raise FileNotFoundError(
        f"No XGBoost model found. Expected {_FROZEN_MODEL} or {_PROVISIONAL_MODEL}"
    )


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, indent=2, default=str, ensure_ascii=False),
        encoding="utf-8",
    )


def _move_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))


def _ensure_runtime_dirs(root: Path) -> None:
    """Create the gitignored runtime caches that the pipeline writes into.

    `data/scratch/` holds the tempdir `tempfile.mkdtemp` writes into; `mkdtemp`
    does NOT create parents, so on a clean checkout it would raise
    FileNotFoundError before any logging. `data/raw/` holds the Yahoo/Alpaca
    history parquet downloaded by xgb.fetch_history (which also mkdirs, but
    centralising the guarantee makes the clean-clone case explicit).
    """
    for sub in ("data/scratch", "data/raw"):
        (root / sub).mkdir(parents=True, exist_ok=True)


# ── Already-done shortcut ────────────────────────────────────────────────────

def _already_complete(run_date: date, root: Path) -> bool:
    final = root / "data" / "weekly" / str(run_date) / "summary.json"
    if not final.exists():
        return False
    try:
        s = json.loads(final.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    strategies = s.get("strategies", {})
    if not strategies:
        return False
    return all(st.get("status") == "ok" for st in strategies.values())


def _existing_summary(run_date: date, root: Path) -> dict | None:
    """Read `data/weekly/<run_date>/summary.json`, or None if missing/bad."""
    final = root / "data" / "weekly" / str(run_date) / "summary.json"
    if not final.exists():
        return None
    try:
        return json.loads(final.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


# ── Steps ────────────────────────────────────────────────────────────────────

def _step_package(
    run_date: date, pkg_root: Path
) -> tuple[Path, list[str], list[str], str | None, str | None]:
    """Build package into pkg_root/<run_date>/.

    Returns (path, notes, alerts, sha, source). `notes` are informational
    (single field nulled); `alerts` are real data failures that must make
    the weekly run red.
    """
    prev_dirs = sorted((_ROOT / "data" / "weekly").glob("*/package.json"))
    prev = prev_dirs[-1] if prev_dirs else None
    pkg = build_package(run_date=run_date, out_dir=pkg_root, prev_package=prev)
    verify_package(pkg)
    sha = (pkg.parent / "package.sha256").read_text(encoding="utf-8").strip()
    meta_file = pkg.parent / "package_meta.json"
    notes: list[str]  = []
    alerts: list[str] = []
    source: str | None = None
    if meta_file.exists():
        mf = json.loads(meta_file.read_text(encoding="utf-8"))
        notes  = list(mf.get("sanity_notes")  or [])
        alerts = list(mf.get("sanity_alerts") or [])
        source = mf.get("price_source")
    return pkg, notes, alerts, sha, source


def _step_agent(variant: str, package_path: Path, run_date: date, out_dir: Path) -> dict:
    return run_variant(variant, package_path, run_date, out_dir)


def _step_xgb(package_path: Path, out_dir: Path, run_date: date | None = None) -> dict:
    model_path = _pick_model(run_date)
    model, meta = load_model(model_path)

    # SHA-256 integrity gate: if the loaded model file's hash differs from
    # what its own meta records, refuse to predict. Only enforced when the
    # meta actually carries `model_sha256` (older metas may not).
    actual_sha = _file_sha256(model_path)
    expected_sha = meta.get("model_sha256")
    if expected_sha and actual_sha != expected_sha:
        raise FrozenModelHashMismatchError(
            f"{model_path.name}: on-disk SHA-256 {actual_sha} differs from "
            f"meta's recorded {expected_sha}. Model file may have been "
            f"swapped; refusing to predict."
        )

    pkg = json.loads(package_path.read_text(encoding="utf-8"))
    as_of = pd.Timestamp(pkg["meta"]["as_of"])
    fetch_history(force=True)
    bundle = load_bundle()

    # Build and persist the feature matrix the prediction uses, in the
    # exact column order the model was trained on. This is the input that,
    # together with the model binary, reproduces the ranking exactly;
    # also feeds the post-test SHAP analysis.
    feats = build_asof(bundle, as_of)
    cols_in_model_order = meta.get("feature_cols", FEATURE_COLS)
    feats_out = feats[cols_in_model_order].copy()
    feats_out.insert(0, "ticker", feats_out.index)
    feats_out.insert(0, "as_of", str(as_of.date()))
    xgb_dir = out_dir / "xgb"
    xgb_dir.mkdir(parents=True, exist_ok=True)
    feats_out.to_csv(xgb_dir / "features.csv", index=False, lineterminator="\n")

    ranking = xgb_rank(as_of, model, meta, bundle=bundle)
    rows = [
        {"rank": int(r), "ticker": row.ticker, "score": float(row.score)}
        for r, row in zip(ranking.index, ranking.itertuples(index=False))
    ]
    model_status = meta.get(
        "status", "frozen" if model_path == _FROZEN_MODEL else "provisional"
    )
    out = {
        "model_path":             str(model_path.relative_to(_ROOT)),
        "model_status":           model_status,
        "model_sha256":           actual_sha,
        "trained_through":        meta.get("trained_through"),
        "git_commit_at_training": meta.get("git_commit"),
        "as_of":                  str(as_of.date()),
        "picks":                  [r["ticker"] for r in rows[:4]],
        "ranking":                rows,
    }
    _write_json(xgb_dir / "prediction.json", out)
    return out


# ── Orchestrator ─────────────────────────────────────────────────────────────

def run_week(
    run_date: date,
    mode: str = "production",
    allow_late: bool = False,
    root: Path = _ROOT,
    now_utc: datetime | None = None,
    snapshot_only: bool = False,
) -> int:
    """Run the pipeline. Returns an exit code (0 ok, 1 step failed, 2 refused).

    snapshot_only=True: build `prices_snapshot.csv` for `run_date` only.
        Skips the package build, both agents, and the XGBoost step —
        i.e. no Anthropic call, no Alpaca-order side effect. Used for
        the 2027-07-04 closeout pass whose only purpose is to archive
        the exit open of the final test week (2027-06-28). See
        `docs/operations.md`.
    """
    if mode not in ("production", "test"):
        raise ValueError(f"mode must be 'production' or 'test', got {mode!r}")

    # Post-test auto-snapshot. Any run_date strictly after `test_end` is an
    # archival pass only: no package, no agents, no XGBoost. Enforced here
    # so a mis-dispatched workflow_dispatch (snapshot_only=false) can never
    # resurrect the agents after the test ends.
    try:
        _test_end = load_test_end()
    except Exception:
        _test_end = None
    if _test_end is not None and run_date > _test_end and not snapshot_only:
        logger.info(
            "run_date %s is after test_end %s — forcing snapshot_only=True.",
            run_date, _test_end,
        )
        snapshot_only = True

    # Already-done shortcut (production only)
    if mode == "production":
        existing = _existing_summary(run_date, root)
        if existing is not None:
            strategies = existing.get("strategies", {}) or {}
            statuses = {k: v.get("status") for k, v in strategies.items()}
            if strategies and all(st == "ok" for st in statuses.values()):
                logger.info(
                    "data/weekly/%s already complete (%s) – nothing to do",
                    run_date, statuses,
                )
                return 0
            # F15: directory exists but is not fully ok. Refuse to rerun
            # to avoid writing the fresh result to data/failed/<…>_duplicate/
            # while the original partial dir stays in place (invisible to
            # orders and watchdog).
            logger.error(
                "Refusing to run: data/weekly/%s already exists with "
                "strategy statuses %s. The pipeline will not overwrite the "
                "existing dir. Move it aside (e.g. mv data/weekly/%s "
                "data/failed/%s_preempted) and rerun.",
                run_date, statuses, run_date, run_date,
            )
            return 2

    # Look-ahead guard
    late = is_past_next_open(run_date, now_utc=now_utc)
    if late and not allow_late:
        logger.error(
            "Refusing to run: current time is past the first NYSE open on-or-after "
            "%s. Pass --allow-late to override.", run_date,
        )
        return 2

    # Build into a temp directory first.
    _ensure_runtime_dirs(root)
    tmp_root  = Path(tempfile.mkdtemp(prefix=f"weekly_{run_date}_", dir=str(root / "data" / "scratch")))
    out_dir   = tmp_root / str(run_date)
    out_dir.mkdir(parents=True, exist_ok=True)
    errors:   list[dict] = []
    notes:    list[str]  = []
    warnings: list[str]  = []
    stamp = _utc_stamp()

    # 1) Package  (skipped in snapshot-only mode)
    package_path: Path | None = None
    package_sha256: str | None = None
    package_source: str | None = None
    if not snapshot_only:
        try:
            package_path, notes, warnings, package_sha256, package_source = _step_package(run_date, tmp_root)
            logger.info("Package built: sha=%s source=%s notes=%d alerts=%d",
                        package_sha256[:12] if package_sha256 else "?",
                        package_source, len(notes), len(warnings))
        except Exception as exc:
            logger.exception("Package step failed")
            errors.append({"step": "package", "error": str(exc),
                           "traceback": traceback.format_exc()})
    else:
        logger.info("snapshot-only mode: skipping package build")

    # 1b) OHLCV snapshot (last 15 sessions up to as_of + dividends + splits).
    # Written on every run — reproducibility log for the July 2027 analysis.
    # Failing the snapshot does NOT fail the pipeline: the agent/XGB can still
    # make decisions off the package. A missing snapshot is an alert, not a note.
    try:
        write_snapshot(run_date, tmp_root)
    except Exception as exc:
        logger.exception("Snapshot step failed")
        warnings.append(f"prices_snapshot.csv not written: {exc}")

    # 2) Agents (parallel) – only if package succeeded AND not snapshot_only
    agent_results: dict[str, dict | None] = {v: None for v in VARIANTS}
    if snapshot_only:
        logger.info("snapshot-only mode: skipping agent variants")
    elif package_path is not None:
        with cf.ThreadPoolExecutor(max_workers=len(VARIANTS)) as ex:
            futures = {
                ex.submit(_step_agent, v, package_path, run_date, out_dir): v
                for v in VARIANTS
            }
            for fut in cf.as_completed(futures):
                v = futures[fut]
                try:
                    agent_results[v] = fut.result()
                except Exception as exc:
                    logger.exception("Agent %s failed", v)
                    errors.append({"step": f"agent/{v}", "error": str(exc),
                                   "traceback": traceback.format_exc()})

    # 3) XGBoost – only if package succeeded AND not snapshot_only
    xgb_result: dict | None = None
    if snapshot_only:
        logger.info("snapshot-only mode: skipping XGBoost prediction")
    elif package_path is not None:
        try:
            xgb_result = _step_xgb(package_path, out_dir, run_date)
        except Exception as exc:
            logger.exception("XGB step failed")
            errors.append({"step": "xgb", "error": str(exc),
                           "traceback": traceback.format_exc()})

    # 4) Summary
    try:
        test_start = load_test_start()
        phase = "test" if run_date >= test_start else "pilot"
    except Exception:
        phase = "unknown"
    summary: dict[str, Any] = {
        "run_date":      str(run_date),
        "phase":         phase,
        "mode":          mode,
        "finished_at":   datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit":    _git_commit(),
        "late_run":      bool(late and allow_late),
        "notes":         notes,
        "warnings":      warnings,
        "package": {
            "path":         f"data/weekly/{run_date}/package.json",
            "sha256":       package_sha256,
            "price_source": package_source,
        },
        "strategies":    {},
        "xgb":           xgb_result,
        "errors":        errors,
    }
    for v in VARIANTS:
        ar = agent_results[v]
        if ar is None:
            summary["strategies"][v] = {"status": "failed", "picks": None}
            continue
        if ar.get("fallback_applied", False):
            summary["strategies"][v] = {
                "status":           "fallback",
                "picks":            None,
                "n_valid_runs":     ar.get("n_valid_runs"),
                "n_runs_requested": ar.get("n_runs"),
                "total_cost_usd":   ar.get("total_cost_usd"),
            }
        else:
            summary["strategies"][v] = {
                "status":           "ok",
                "picks":            ar.get("picks"),
                "n_valid_runs":     ar.get("n_valid_runs"),
                "n_runs_requested": ar.get("n_runs"),
                "total_cost_usd":   ar.get("total_cost_usd"),
            }
    if xgb_result is not None:
        summary["strategies"]["xgb"] = {
            "status": "ok", "picks": xgb_result["picks"],
            "model":  xgb_result["model_path"],
        }
    else:
        summary["strategies"]["xgb"] = {"status": "failed", "picks": None}

    if snapshot_only:
        # Replace the strategies block with an explicit marker so the file
        # cannot be mistaken for a real trading week by later readers.
        summary["strategies"] = {}
        summary["snapshot_only"] = True
    _write_json(out_dir / "summary.json", summary)
    if errors:
        _write_json(out_dir / "errors.json", errors)

    # 5) Decide final destination
    if snapshot_only:
        # Closeout / archive-only run. Lands in data/weekly/<run_date>/ as
        # long as prices_snapshot.csv was produced; otherwise data/failed/.
        snap_ok = (out_dir / "prices_snapshot.csv").exists() and not errors
        if snap_ok:
            dest = root / "data" / "weekly" / str(run_date)
            if dest.exists():
                dest = root / "data" / "failed" / f"{run_date}_{stamp}_duplicate"
        else:
            dest = root / "data" / "failed" / f"{run_date}_{stamp}"
        _move_atomic(out_dir, dest)
        shutil.rmtree(tmp_root, ignore_errors=True)
        logger.info("[snapshot-only] outputs saved to %s", dest.relative_to(root))
        return 0 if snap_ok else 1

    all_ok = (not errors) and all(
        st["status"] == "ok" for st in summary["strategies"].values()
    )
    if mode == "test":
        dest = root / "data" / "test_runs" / f"{run_date}_{stamp}"
        _move_atomic(out_dir, dest)
        shutil.rmtree(tmp_root, ignore_errors=True)
        logger.info("[test] outputs saved to %s", dest.relative_to(root))
        return 0 if all_ok else 1

    if all_ok:
        dest = root / "data" / "weekly" / str(run_date)
        if dest.exists():
            # Preempted by a concurrent writer; keep the fresh run on the side.
            dest = root / "data" / "failed" / f"{run_date}_{stamp}_duplicate"
    else:
        dest = root / "data" / "failed" / f"{run_date}_{stamp}"
    _move_atomic(out_dir, dest)
    shutil.rmtree(tmp_root, ignore_errors=True)
    logger.info("Outputs saved to %s", dest.relative_to(root))
    return 0 if all_ok else 1


# ── CLI ──────────────────────────────────────────────────────────────────────

def _parse_run_date(raw: str | None, today: date | None = None) -> date:
    """Parse --run-date. When absent, return the most-recent Sunday (UTC today
    if today is Sunday), matching the resolve step in weekly_run.yml.
    """
    if raw:
        return date.fromisoformat(raw)
    t = today if today is not None else date.today()
    # Python weekday(): Mon=0 … Sun=6. (wd + 1) % 7 maps Sun→0, Mon→1 … Sat→6.
    from datetime import timedelta
    return t - timedelta(days=(t.weekday() + 1) % 7)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )
    p = argparse.ArgumentParser()
    p.add_argument("--run-date",  help="YYYY-MM-DD (defaults to the most recent Sunday)")
    p.add_argument("--mode",      default="production", choices=("production", "test"))
    p.add_argument("--allow-late", action="store_true",
                   help="Run even if the first NYSE open after run_date has passed")
    p.add_argument("--snapshot-only", action="store_true",
                   help="Write only prices_snapshot.csv; skip package build, "
                        "both agent variants, and XGBoost. Used for the "
                        "2027-07-04 closeout run — see docs/operations.md.")
    args = p.parse_args()
    run_date = _parse_run_date(args.run_date)
    logger.info("Starting weekly pipeline for %s (mode=%s, snapshot_only=%s)",
                run_date, args.mode, args.snapshot_only)
    rc = run_week(run_date, mode=args.mode, allow_late=args.allow_late,
                  snapshot_only=args.snapshot_only)
    logger.info("Pipeline finished with exit code %d", rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
