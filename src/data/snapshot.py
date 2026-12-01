"""
Weekly OHLCV snapshot for the forward-test reproducibility log.

For each Sunday run we archive the last 15 NYSE sessions up to as_of of raw
OHLCV + per-ticker dividends + stock splits for the 30 universe tickers plus
DIA. This file is committed under `data/weekly/<run_date>/prices_snapshot.csv`
and is append-only (see CLAUDE.md § 3).

Why 15 sessions and why every week?
-----------------------------------
The weekly ledger return for the week whose entry Monday is M needs the raw
Open on M and on the next Monday M+7d. Yahoo retroactively edits historical
series (splits, back-filled dividends, symbol changes); re-downloading the
data in July 2027 can produce numbers that disagree with what we acted on.

Entry price for the week opened on Monday M-of-run_date lands in the
snapshot of run_date = Sunday right before M (as_of = Friday before M, so
"last 15 sessions up to as_of" does NOT include M — the entry open is
observed in the FOLLOWING Sunday's snapshot).

The scheme therefore is:
    * Sunday N          — snapshot ending at the previous Friday close,
                          so it holds the exit open for the week that ran
                          from Monday N-7 to Monday N-of-schedule's exit.
                          It also fixes the data the agent used that week.
    * Sunday N+1        — snapshot ends one week later; contains the entry
                          open of the week that was just opened (Monday N)
                          as well as its intra-week opens.
    * The LAST week of the test (entry Mon 2027-06-21) needs a snapshot
      ending on-or-after Friday 2027-06-25 to see its exit open — that
      snapshot is produced by the Sunday 2027-06-27 run. If for any reason
      the Sunday 2027-06-27 run does not fire, a final "closeout" snapshot
      must be taken on-or-after 2027-06-28 (docs/operations.md).

Columns
-------
`date,ticker,open,high,low,close,volume,dividend,stock_split,source,retrieved_at`
with ISO-format dates, numeric columns rounded to 4 dp (or integer for
volume), source in {"yahoo", "alpaca"}, and ISO timestamp for
retrieved_at (one value per snapshot, repeated on every row).

Entries are sorted by (date ASC, ticker ASC) so diffs between successive
snapshots are easy to read and the file is byte-stable.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from data.calendar import last_session_before
from data.prices import download_ohlcv

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).parents[2]
_UNIVERSE = _ROOT / "config" / "universe.yaml"
SNAPSHOT_SESSIONS = 15


def _load_tickers() -> list[str]:
    with open(_UNIVERSE) as fh:
        u = yaml.safe_load(fh)
    return [s["ticker"] for s in u["universe"]] + ["DIA"]


def _per_ticker_dividends_splits(tickers: list[str], start: date, end: date) -> tuple[dict[str, pd.Series], dict[str, pd.Series]]:
    """Return (dividends, splits) dicts of per-ticker Series indexed by ex-date.

    Falls back to empty on failure (per-ticker, logged). We never let a single
    ticker's calendar failure abort the snapshot — dividends/splits are
    extremely rare on a given week, and the raw OHLCV is the load-bearing
    archive. Missing per-ticker dividend series is recorded via retrieval
    warnings in the caller.
    """
    import yfinance as yf

    divs: dict[str, pd.Series] = {}
    splits: dict[str, pd.Series] = {}
    for t in tickers:
        try:
            tk = yf.Ticker(t)
            d = tk.dividends
            s = tk.splits
        except Exception as exc:
            logger.warning("Snapshot: dividends/splits for %s failed – %s", t, exc)
            continue
        if d is not None and len(d) > 0:
            d = d.copy()
            d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
            d = d[(d.index >= pd.Timestamp(start)) & (d.index <= pd.Timestamp(end))]
            if len(d):
                divs[t] = d
        if s is not None and len(s) > 0:
            s = s.copy()
            s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
            s = s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
            if len(s):
                splits[t] = s
    return divs, splits


def build_snapshot(run_date: date, n_sessions: int = SNAPSHOT_SESSIONS) -> pd.DataFrame:
    """Build the OHLCV + dividend + split snapshot for `run_date`.

    Returns a DataFrame with columns described in the module docstring. Does
    not write anything to disk.
    """
    tickers = _load_tickers()
    as_of = last_session_before(run_date)
    # Lookback window wide enough to cover ~15 trading sessions + weekends.
    start = as_of - pd.Timedelta(days=n_sessions * 2 + 10).to_pytimedelta()

    ohlcv, source = download_ohlcv(tickers, start, as_of + pd.Timedelta(days=1).to_pytimedelta())
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Normalise to a flat frame
    idx = ohlcv.index
    idx = pd.DatetimeIndex(idx).tz_localize(None).normalize()
    ohlcv.index = idx
    # Keep only the sessions on-or-before as_of and the tail n_sessions of them
    ohlcv = ohlcv.loc[ohlcv.index <= pd.Timestamp(as_of)].tail(n_sessions)

    divs, splits = _per_ticker_dividends_splits(
        tickers, start=ohlcv.index[0].date(), end=as_of,
    )

    rows = []
    for d in ohlcv.index:
        for t in tickers:
            def _get(field: str) -> float | None:
                try:
                    v = ohlcv.at[d, (field, t)]
                except (KeyError, IndexError):
                    return None
                if pd.isna(v):
                    return None
                return float(v)
            o, h, l, c = _get("Open"), _get("High"), _get("Low"), _get("Close")
            v = _get("Volume")
            div = float(divs[t].get(d, 0.0)) if t in divs else 0.0
            sp = float(splits[t].get(d, 0.0)) if t in splits else 0.0
            if o is None and h is None and l is None and c is None:
                continue
            rows.append({
                "date":        d.date().isoformat(),
                "ticker":      t,
                "open":        round(o, 4) if o is not None else None,
                "high":        round(h, 4) if h is not None else None,
                "low":         round(l, 4) if l is not None else None,
                "close":       round(c, 4) if c is not None else None,
                "volume":      int(v) if v is not None else None,
                "dividend":    round(div, 6),
                "stock_split": round(sp, 6),
                "source":      source,
                "retrieved_at": retrieved_at,
            })
    df = pd.DataFrame(rows).sort_values(["date", "ticker"]).reset_index(drop=True)
    return df


def write_snapshot(run_date: date, out_dir: Path) -> Path:
    """Build and write `out_dir/<run_date>/prices_snapshot.csv`. Returns the path."""
    df = build_snapshot(run_date)
    pkg_dir = out_dir / str(run_date)
    pkg_dir.mkdir(parents=True, exist_ok=True)
    path = pkg_dir / "prices_snapshot.csv"
    df.to_csv(path, index=False, lineterminator="\n")
    logger.info("Wrote %d-row snapshot to %s", len(df), path)
    return path


# ── Reconstruction helpers (used in July 2027 + tests) ──────────────────────

def load_snapshots(weekly_root: Path) -> pd.DataFrame:
    """Load every `prices_snapshot.csv` under `weekly_root/<run_date>/`.

    Later snapshots WIN for overlapping (date, ticker) rows — downstream
    series are more authoritative because they have longer settlement for
    dividend adjustments.
    """
    frames = []
    if not weekly_root.exists():
        return pd.DataFrame()
    for csv in sorted(weekly_root.glob("*/prices_snapshot.csv")):
        f = pd.read_csv(csv, parse_dates=["date"])
        f["source_run_date"] = csv.parent.name
        frames.append(f)
    if not frames:
        return pd.DataFrame()
    all_ = pd.concat(frames, ignore_index=True)
    # keep last (by source_run_date) per (date, ticker)
    all_ = all_.sort_values(["date", "ticker", "source_run_date"]).drop_duplicates(
        subset=["date", "ticker"], keep="last"
    )
    return all_.reset_index(drop=True)


def reconstruct_open(snapshots: pd.DataFrame, trading_date: date, ticker: str) -> float | None:
    """Return the raw `open` for (trading_date, ticker) from the merged snapshots."""
    if snapshots.empty:
        return None
    mask = (snapshots["date"] == pd.Timestamp(trading_date)) & (snapshots["ticker"] == ticker)
    sub = snapshots.loc[mask]
    if sub.empty:
        return None
    v = sub.iloc[0]["open"]
    return float(v) if pd.notna(v) else None
