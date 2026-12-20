"""Macro / earnings / fundamentals fetch failures must be surfaced into
package data_notes and into package_meta.sanity_alerts (which becomes
summary.warnings). If fundamentals fail for 25 or more tickers out of
30, the package build must abort.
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

import data.package as package_module
import data.earnings as earnings_module
from data.package import (
    build_package, FundamentalsFailureError, FUNDAMENTALS_FAIL_THRESHOLD,
    _fetch_fundamentals,
)


def _tiny_prices(ticker_universe: list[str]) -> pd.DataFrame:
    """A minimal price frame covering the dates we need for run_date=2026-11-29."""
    # 2026-11-27 is a Friday (early close); we need enough sessions for 1q=63.
    idx = pd.bdate_range("2026-05-01", "2026-11-27")
    data = {t: list(range(100, 100 + len(idx))) for t in ticker_universe + ["DIA"]}
    return pd.DataFrame(data, index=idx, dtype=float)


def _stub_everything(monkeypatch: pytest.MonkeyPatch,
                     tickers: list[str],
                     fund_failed: set[str] | None = None,
                     earnings_failed: set[str] | None = None,
                     macro_failed: set[str] | None = None,
                     ) -> None:
    fund_failed = fund_failed or set()
    earnings_failed = earnings_failed or set()
    macro_failed = macro_failed or set()

    def fake_download_close(all_tickers, start, end):
        return _tiny_prices([t for t in all_tickers if t != "DIA"]), "yahoo"
    monkeypatch.setattr("data.prices.download_close", fake_download_close)

    import data.prices as prices_mod
    monkeypatch.setattr(prices_mod, "download_close", fake_download_close)

    # Fundamentals: succeed for everyone but the failure set
    def fake_fundamentals(ts):
        out = {}
        failed = []
        for t in ts:
            if t in fund_failed:
                failed.append(t)
                out[t] = {"pe_trailing": None, "dividend_yield": None,
                          "shares_outstanding": None, "market_cap": None}
            else:
                out[t] = {"pe_trailing": 15.0, "dividend_yield": 2.0,
                          "shares_outstanding": 1_000_000_000, "market_cap": 350_000_000_000}
        return out, failed
    monkeypatch.setattr(package_module, "_fetch_fundamentals", fake_fundamentals)

    # Earnings: inject fetch_failed status
    def fake_fetch_earnings(run_date=None):
        rows = []
        for t in tickers:
            if t in earnings_failed:
                rows.append({"ticker": t, "company": t, "next_earnings_date": None,
                             "status": "fetch_failed"})
            else:
                rows.append({"ticker": t, "company": t, "next_earnings_date": None,
                             "status": "none"})
        return rows
    monkeypatch.setattr("data.earnings.fetch_earnings", fake_fetch_earnings)

    # Macro: inject error flag
    def fake_fetch_macro(as_of):
        rows = []
        for sid in ("DFEDTARU", "CPIAUCSL", "DGS10"):
            if sid in macro_failed:
                rows.append({"id": sid, "name": sid, "unit": "%", "transform": "latest",
                             "value": None, "obs_date": None, "error": "stub"})
            else:
                rows.append({"id": sid, "name": sid, "unit": "%", "transform": "latest",
                             "value": 4.0, "obs_date": "2026-11-27"})
        return rows
    monkeypatch.setattr("data.macro.fetch_macro", fake_fetch_macro)


def _universe_from_yaml() -> list[str]:
    import yaml
    with open(ROOT / "config" / "universe.yaml") as fh:
        u = yaml.safe_load(fh)
    return [s["ticker"] for s in u["universe"]]


def test_macro_failure_surfaces_to_data_notes(monkeypatch, tmp_path):
    tickers = _universe_from_yaml()
    _stub_everything(monkeypatch, tickers, macro_failed={"CPIAUCSL"})
    pkg_path = build_package(run_date=date(2026, 11, 29), out_dir=tmp_path)
    pkg = json.loads(pkg_path.read_text())
    meta = json.loads((pkg_path.parent / "package_meta.json").read_text())

    # Fetch failures land in sanity_alerts (an alert, not a note).
    assert any("CPIAUCSL" in a for a in meta["sanity_alerts"]), meta["sanity_alerts"]
    assert any("CPIAUCSL" in n for n in pkg["data_notes"]), pkg["data_notes"]


def test_earnings_failure_changes_note(monkeypatch, tmp_path):
    tickers = _universe_from_yaml()
    _stub_everything(monkeypatch, tickers, earnings_failed=set(tickers))
    pkg_path = build_package(run_date=date(2026, 11, 29), out_dir=tmp_path)
    pkg = json.loads(pkg_path.read_text())
    meta = json.loads((pkg_path.parent / "package_meta.json").read_text())

    # Note changed to explicit "unavailable"
    assert "unavailable" in pkg["earnings"]["note"].lower(), pkg["earnings"]["note"]
    # Fetch failures surface as alerts, not notes.
    assert any("fetch failed for" in a.lower() for a in meta["sanity_alerts"])


def test_fundamentals_partial_failure_is_a_warning(monkeypatch, tmp_path):
    tickers = _universe_from_yaml()
    # 2 failures — below threshold, must NOT raise
    failed = set(tickers[:2])
    _stub_everything(monkeypatch, tickers, fund_failed=failed)
    pkg_path = build_package(run_date=date(2026, 11, 29), out_dir=tmp_path)
    pkg = json.loads(pkg_path.read_text())
    assert any("Fundamentals fetch failed for 2" in n for n in pkg["data_notes"])


def test_fundamentals_total_failure_raises(monkeypatch, tmp_path):
    tickers = _universe_from_yaml()
    # 25 failures → at threshold, must raise
    failed = set(tickers[:FUNDAMENTALS_FAIL_THRESHOLD])
    _stub_everything(monkeypatch, tickers, fund_failed=failed)
    with pytest.raises(FundamentalsFailureError):
        build_package(run_date=date(2026, 11, 29), out_dir=tmp_path)


def test_fetch_fundamentals_counts_only_exceptions(monkeypatch):
    """A successful call returning None values is NOT a failure."""
    import data.package as pm
    import yfinance

    class FakeTicker:
        def __init__(self, sym):
            self.sym = sym
        @property
        def info(self):
            if self.sym == "BOOM":
                raise RuntimeError("stub")
            # Successful call with None fields
            return {"trailingPE": None, "dividendYield": None,
                    "sharesOutstanding": None, "marketCap": None}

    monkeypatch.setattr(pm.yf, "Ticker", FakeTicker)
    out, failed = pm._fetch_fundamentals(["AAPL", "BOOM", "MSFT"])
    assert failed == ["BOOM"]
    assert out["AAPL"]["pe_trailing"] is None
    assert out["MSFT"]["pe_trailing"] is None


def test_earnings_fetch_failed_sentinel(monkeypatch):
    """When calendar fetch raises, status is 'fetch_failed' (not 'none')."""
    import yfinance

    class FakeTicker:
        def __init__(self, sym):
            self.sym = sym
        @property
        def calendar(self):
            raise RuntimeError("stub")

    monkeypatch.setattr(earnings_module.yf, "Ticker", FakeTicker)
    res = earnings_module.fetch_earnings(tickers=["AAPL"], run_date=date(2026, 11, 29))
    assert len(res) == 1
    assert res[0]["status"] == "fetch_failed"
    assert res[0]["next_earnings_date"] is None
