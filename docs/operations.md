# Operations notebook — forward test 2026-12-06 … 2027-06-21

This file describes the recurring operational tasks performed during the
forward test and the one-off tasks that bracket it. It supplements the
pre-test checklist in `docs/harmonogram_do_pilotazu.md` and the
scheduler details in `docs/external_scheduler.md`.

## Weekly OHLCV snapshot (reproducibility log)

Every Sunday run writes `data/weekly/<run_date>/prices_snapshot.csv` with
the last 15 NYSE sessions up to `as_of` of raw OHLCV, per-ticker cash
dividends, and stock splits for the 30 universe tickers plus DIA.
Columns:

```
date,ticker,open,high,low,close,volume,dividend,stock_split,source,retrieved_at
```

### How weekly returns are reconstructed from the archive

The ledger uses raw `Open[entry_date]` and `Open[exit_date]`, plus any
cash dividend with ex-date in `(entry_date, exit_date]`. These three
numbers are observed at different times:

| What | Where it first appears |
|------|------------------------|
| `as_of` row for week t (the data the agent saw) | `data/weekly/<Sunday_t>/prices_snapshot.csv` |
| `entry_date` open of week t (first Mon of week t) | `data/weekly/<Sunday_t+1>/prices_snapshot.csv` |
| `exit_date` open of week t (first Mon of week t+1) | `data/weekly/<Sunday_t+2>/prices_snapshot.csv` |
| Dividends with ex-date in `(entry, exit]` | `data/weekly/<Sunday_t+2>/prices_snapshot.csv` |

`src/data/snapshot.load_snapshots(data/weekly)` reads every
`prices_snapshot.csv` under `data/weekly/` and keeps the latest row for
each (date, ticker). Later snapshots win because yfinance back-fills and
occasionally corrects dividend/split rows. The merged frame is the
authoritative source for the July 2027 recomputation.

### Closeout snapshot after the final week

The 28-week forward test ends with `run_date = 2027-06-13` (entry
Mon 2027-06-14, exit Mon 2027-06-21). For every run_date strictly
after `test_end = 2027-06-13` (set in `config/settings.yaml`), the
weekly pipeline **auto-forces snapshot-only mode** regardless of the
workflow input — no package, no agents, no XGBoost. Agent cost after
2027-06-13 is therefore zero even if a dispatch forgets the flag.

The **closeout snapshot is the normal Sunday run on 2027-06-27**.
Its 15-session window runs from Fri 2027-06-05 back-to-forward through
Fri 2027-06-25, so it contains Mon 2027-06-21 — the exit open of the
last test week. After that run commits
`data/weekly/2027-06-27/prices_snapshot.csv`, **all cron-job.org
dispatches can be disabled** (the in-repo crons also stop mattering).

If the regular Sunday 2027-06-27 run is skipped for any reason:

| Input (workflow_dispatch) | Value |
|---------------------------|-------|
| `run_date` | `2027-06-27` |
| `mode` | `production` |
| `snapshot_only` | `true` (optional — auto-forced for post-test dates) |

Fire it manually on or before Fri 2027-07-02. The job writes only
`data/weekly/2027-06-27/prices_snapshot.csv` plus a stub `summary.json`
with `"snapshot_only": true` and `"strategies": {}`, skipping the
package build, both agent variants, and the XGBoost step. Enforced
by `run_week(snapshot_only=True)` and regression-tested in
`tests/test_snapshot_only.py` and `tests/test_post_test_autoswitch.py`.

If the snapshot step fails for any reason (Yahoo throttling, etc.)
the job exits non-zero and the artefact lands in `data/failed/`;
rerun after a short wait.

## Monday orders watchdogs

- **Hourly summary.json check (watchdog.yml)** — Monday mornings only.
- **Daily missing-orders check (`scripts/check_missing_orders.py`)** —
  Mon–Fri 21:15 Europe/Warsaw. Fails if NYSE was open today, the entry
  session of the latest week has arrived, and at least one of the three
  strategies has no live orders ledger by 21:00 Warsaw (19:15 UTC during
  US DST, 20:15 UTC during winter).

See `docs/external_scheduler.md` for the cron-job.org dispatch details,
including the 21:15 Warsaw slot added for the missing-orders check.

## Pending orders ledger: what to do when the broker job crashes mid-submit

The broker (`src/broker/orders.py`) writes a *pending* ledger before the
first `_submit` call for each strategy and overwrites it with the latest
list of `orders_submitted` ids after every subsequent `_submit`. If the
process is killed in that window, the file left on disk has
`"pending": true` and either an empty or partial `orders_submitted`
list.

A later cron tick (same run_dir, same strategy) decides what to do based
on that state:

| State | Decision | What the code does |
|-------|----------|--------------------|
| `orders_submitted` empty AND Alpaca shows 0 orders for this account since the entry session | **auto-retry** | Log it, overwrite pending with a fresh pending record, submit from scratch. No operator action needed. |
| `orders_submitted` has ≥1 id | **refuse** | Raise `PendingLedgerError`, the job exits non-zero, the operator gets an email. |
| `orders_submitted` empty but Alpaca shows ≥1 order | **refuse** | Same. |

### Operator procedure for the refuse case

1. **Do not delete or edit** anything under `data/weekly/<Sunday>/`.
2. Open the Alpaca paper account dashboard for the affected strategy
   and compare *orders submitted today* against the planned orders in
   `data/weekly/<Sunday>/orders/<strategy>.json` (the pending ledger)
   and against `data/weekly/<Sunday>/summary.json:strategies.<strategy>.picks`.
3. Decide on one of:
   - **complete**: the account ended up matching the target allocation
     (4 picks at ~25% each, no non-picks). No further submissions
     needed.
   - **retry**: the account is NOT at target; you've reviewed the
     Alpaca orders tab and either (a) all submitted orders were
     cancelled/rejected and show no fills, or (b) you cancelled any
     dangling orders yourself. The code can safely re-submit the whole
     plan.
4. Create a *reconciled annotation* file (append-only — does not
   modify the pending ledger):

   ```
   data/weekly/<Sunday>/orders/<strategy>.reconciled.json
   {
     "resolution": "complete",        // or "retry"
     "operator": "<your-github-user>",
     "timestamp": "2027-01-19T14:05:00+00:00",
     "notes": "Short description of what you observed on Alpaca and why."
   }
   ```

   Commit and push it to `main`.

5. Wait for the next `monday_orders` cron tick (or trigger
   `workflow_dispatch` manually). The script reads the annotation and
   either skips the strategy (complete) or re-submits from scratch
   (retry), replacing the pending ledger with a fresh pending → final
   cycle in the retry case.

The pending ledger itself is NEVER deleted. It stays in `data/weekly/`
as part of the audit trail, alongside the final ledger that completes
the week.

## File integrity

Every artefact in `data/weekly/<Sunday>/` is append-only after the commit
that created it. The only exception is the live orders ledger for a
given strategy, which transitions pending → final (or pending →
overwritten by an auto-retry's pending → final) within the same week.
Operator reconciliation decisions are always recorded as a separate
`<strategy>.reconciled.json` annotation, never by editing the ledger.
`data/scratch/` and `data/raw/` are gitignored working caches.
