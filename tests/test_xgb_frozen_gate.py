"""`_pick_model` must fail loudly when run_date >= test_start and the
frozen model is missing; `_step_xgb` must refuse to predict when the
loaded model's SHA-256 does not match its meta.

Also pins the feature-matrix side-effect: features.csv written to
`<out_dir>/xgb/features.csv` in `meta.feature_cols` order, and
`prediction.json` carries `model_sha256`.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pipeline.weekly as weekly  # noqa: E402
from pipeline.weekly import (  # noqa: E402
    _pick_model, FrozenModelMissingError, FrozenModelHashMismatchError,
    _file_sha256,
)


def test_pick_model_prefers_frozen():
    # The frozen model is present in the repo after commit; just assert the
    # helper returns it when run_date is a test week.
    picked = _pick_model(run_date=date(2026, 12, 6))
    assert picked.name == "xgb_frozen.json"


def test_pick_model_refuses_provisional_fallback_in_test_window(tmp_path, monkeypatch):
    # Point the module constants at a tmp dir where neither model exists.
    missing_frozen = tmp_path / "models" / "xgb_frozen.json"
    missing_provis = tmp_path / "models" / "xgb_provisional.json"
    missing_provis.parent.mkdir(parents=True)
    missing_provis.write_text("not really a model")

    monkeypatch.setattr(weekly, "_FROZEN_MODEL", missing_frozen)
    monkeypatch.setattr(weekly, "_PROVISIONAL_MODEL", missing_provis)

    # Before test_start: falls back to provisional (behaviour preserved for
    # pilot reruns).
    assert _pick_model(run_date=date(2026, 11, 29)) == missing_provis

    # On or after test_start: refuses.
    with pytest.raises(FrozenModelMissingError):
        _pick_model(run_date=date(2026, 12, 6))


def test_step_xgb_hash_mismatch_refuses(tmp_path, monkeypatch):
    """If the frozen model binary doesn't match its meta's SHA-256,
    `_step_xgb` must raise and not write a prediction.
    """
    # Point frozen at a fake file whose meta carries the wrong hash.
    fake_model = tmp_path / "xgb_frozen.json"
    fake_meta = fake_model.with_name("xgb_frozen.meta.json")
    fake_model.write_bytes(b"not a real model")
    fake_meta.write_text(json.dumps({
        "params": {"max_depth": 4, "learning_rate": 0.03, "n_estimators": 200},
        "feature_cols": ["mom_1w", "mom_4w", "mom_12w", "mom_26w", "vol_20d",
                         "rel_volume_5_60", "range_20d", "dist_ma50",
                         "dist_ma200", "ret_vs_dia_4w"],
        "train_rows": 1, "train_weeks": 1,
        "trained_through": "2026-11-20",
        "model_sha256": "deadbeef" * 8,   # deliberately wrong
    }))

    monkeypatch.setattr(weekly, "_FROZEN_MODEL", fake_model)

    # Stub load_model to avoid XGBoost actually loading a bogus file.
    class _FakeModel:
        def predict(self, X): raise AssertionError("must not be called")
    monkeypatch.setattr(weekly, "load_model",
                        lambda p: (_FakeModel(), json.loads(fake_meta.read_text())))

    pkg_dir = tmp_path / "pkg"; pkg_dir.mkdir()
    pkg = pkg_dir / "package.json"
    pkg.write_text(json.dumps({"meta": {"as_of": "2026-11-27"}}))
    out_dir = tmp_path / "out"; out_dir.mkdir()

    # Stub the fetch + bundle so we never hit the network; the hash check
    # fires first anyway.
    monkeypatch.setattr(weekly, "fetch_history", lambda force=True: None)
    monkeypatch.setattr(weekly, "load_bundle", lambda: None)

    with pytest.raises(FrozenModelHashMismatchError):
        weekly._step_xgb(pkg, out_dir, run_date=date(2026, 12, 6))


def test_prediction_json_carries_model_sha_and_features_csv_written(tmp_path):
    """Real end-to-end on the committed frozen model: features.csv has the
    model's feature columns in order and prediction.json has model_sha256."""
    pkg_dir = tmp_path / "pkg"; pkg_dir.mkdir()
    pkg = pkg_dir / "package.json"
    pkg.write_text(json.dumps({"meta": {"as_of": "2026-11-27"}}))
    out_dir = tmp_path / "out"; out_dir.mkdir()

    result = weekly._step_xgb(pkg, out_dir, run_date=date(2026, 12, 6))

    # prediction.json carries model_sha256 equal to the actual file hash
    pred = json.loads((out_dir / "xgb" / "prediction.json").read_text())
    assert pred["model_sha256"] == _file_sha256(weekly._FROZEN_MODEL)
    assert pred["model_status"] == "frozen"

    # features.csv exists and has the right columns in meta order
    feat_csv = out_dir / "xgb" / "features.csv"
    assert feat_csv.exists()
    import csv
    with open(feat_csv) as fh:
        header = next(csv.reader(fh))
    # First two columns are as_of and ticker, then the model features in order.
    assert header[:2] == ["as_of", "ticker"]
    meta = json.loads(weekly._FROZEN_MODEL.with_name("xgb_frozen.meta.json").read_text())
    assert header[2:] == meta["feature_cols"]
