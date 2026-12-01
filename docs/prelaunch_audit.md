# Pre-launch audit — forward test starts 2026-12-06

Scope: read-only audit of the repository on `main` at commit `bdb36f4`,
performed on 2026-12-01. No code, config, prompt, data, workflow or
remote state was modified. No Anthropic calls, no Alpaca writes. All
simulations ran in-process against the real code with synthetic data or
with `--allow-late=False` / `now_utc` overrides.

## Severity legend

- **BLOCKER** — must be fixed before the first Sunday run on 2026-12-06.
- **HIGH** — fix before end of December 2026 (first ~3 test weeks).
- **LOW** — hygiene; address when convenient.
- **PASS** — verified, no action needed.

## Summary of FAIL / RISK findings, sorted by severity

| ID | Severity | Area | Status | Short |
|----|----------|------|--------|-------|
| F01 | **BLOCKER** | XGBoost | FAIL | No `models/xgb_frozen.json`; test would start on the `provisional` model. |
| F02 | **BLOCKER** | Universe | FAIL | `config/universe.yaml` still has `status: draft`; agent prompt shows `"universe_version": "draft"` and `"as of 2026-11-04"`. |
| F03 | **BLOCKER** | Cost budget | RISK | Pilot runs cost 3.15–3.19 USD / week → projected 28-week total ≈ **88.8 USD**, 27 % over the 65–70 USD budget stated in CLAUDE.md. |
| F04 | **HIGH** | Reproducibility | RISK | Raw Monday-open prices and dividends are **not** archived weekly; `data/raw/` is gitignored. July 2027 recomputation depends on Yahoo serving back the same series. |
| F05 | **HIGH** | Silent failure | RISK | `src/data/macro.py:96` catches `Exception` per series and writes `value:null, obs_date:null, error:...`. The pipeline continues and the agent receives a degraded macro table without the pipeline flagging it. |
| F06 | **HIGH** | Silent failure | RISK | `src/data/earnings.py:54` returns `None` on any yfinance exception → earnings silently empty; no warning surfaces into `summary.json`. |
| F07 | **HIGH** | Silent failure | RISK | `src/data/package.py:_fetch_fundamentals` catches `Exception` per ticker and fills nulls. If Yahoo throttles all 30 tickers the agent sees all-null fundamentals and no warning is raised. |
| F08 | **HIGH** | Logging rule 5 | FAIL | CLAUDE.md requires the **package hash in the log of every variant**. Per-run `run.json` does not carry `package_sha256` (only `aggregate.json` and `summary.json` do). On `n_runs=1` there is no `aggregate.json`, so the hash is absent from the run's own log. |
| F09 | **HIGH** | Model provenance | RISK | `_step_xgb` records `model_path` and `git_commit_at_training` but **not the SHA-256 of the model binary actually loaded**. If someone swapped the file without changing the path, the record would not detect it. |
| F10 | **HIGH** | Orders / partial failure | RISK | If `process_strategy` is killed between `_submit` and `_write_json` (lines 306–317), the submitted orders exist on Alpaca but no ledger is written. A subsequent retry re-snapshots and **may double-submit** (paper account still, so bounded, but still a real exposure). |
| F11 | **HIGH** | Monday orders fallback | RISK | On a holiday Monday (MLK 2027-01-18, Presidents 2027-02-15, Memorial 2027-05-31) the `monday_orders` cron fires, Alpaca reports closed, script `return 0` with no explicit "orders deferred" signal. Watchdog is only configured for Monday; no signal exists that Tuesday still has to run. |
| F12 | **HIGH** | Workflow secrets | FAIL | `monday_orders.yml` requires `ALPACA_KEY_CLAUDE_WEB` / `ALPACA_SECRET_CLAUDE_WEB` / `_NOWEB` / `_XGB`. `.env.example` lists them; the repo has no central doc that says which GitHub Secrets must be set, so an operator cannot verify completeness without digging through YAML. |
| F13 | **LOW** | Silent 0 | RISK | `src/pipeline/weekly.py:208–210` early-returns 0 when `_already_complete` is true. Correct behaviour, but there is no log line that lists the strategies that are "ok" — a Monday-backup run that exits with "already complete" looks the same whether the Sunday run was healthy or whether `_already_complete` short-circuited on a stale dir. |
| F14 | **LOW** | CLI default | FAIL | `src/pipeline/weekly.py:_parse_run_date(None)` falls back to `date.today()` instead of the "most recent Sunday" rule the workflow uses. A manual local run with no `--run-date` on a Monday would build a package for a Monday as_of, producing an off-calendar artefact. |
| F15 | **LOW** | Append-only edge | RISK | `weekly.py:340–344` sends a fresh successful run to `data/failed/<date>_<stamp>_duplicate/` if `data/weekly/<date>/` already exists. Good safety, but the fresh run (which may be the **correct** one) is then invisible to the orders flow and to the watchdog. |
| F16 | **LOW** | Cost guard semantics | PASS / NOTE | `cost_guard_usd: 3.0` is **per attempt**, not per week. Max observed per-attempt cost in pilots is 1.06 USD, so the guard would not trip on normal weeks. However the comment on line 36 of `settings.yaml` says "abort a single run" — operator-ambiguous wording; a reader might expect per-week. |
| F17 | **LOW** | Documentation | FAIL | `docs/plan_pracy_v5.md:138` still lists "plus sektor" as an XGBoost feature; `src/xgb/features.FEATURE_COLS` has no sector. Marked superseded by `docs/zmiany_do_planu.md 2026-11-10`, but anyone reading plan_v5 standalone will be wrong. |
| F18 | **LOW** | Documentation | FAIL | `src/xgb/features.py:21` docstring ends with "sector categorical (str; dummified in dataset.py)" — stale; sector is loaded but never used as a model feature in training or prediction. |
| F19 | **LOW** | Workflow comment | FAIL | `monday_orders.yml` cron slots documented as "52 14, 37 16, 41 18 UTC"; `docs/external_scheduler.md` recommends "16:05, 18:05, 20:05 Warsaw" from an external scheduler. These two schedules co-exist (both armed) and no comment explains that the in-repo cron is a backup. |
| F20 | **LOW** | Secrets scan | PASS | No `sk-ant-…`, `github_pat_…`, Alpaca-key-shaped string, or FRED key found in `git log -p` or in the working tree; `.env` is in `.gitignore` and was never committed (`git ls-files .env` returns nothing). |
| F21 | **LOW** | Missing tests | FAIL | No test covers: (a) macro/earnings silent-null behaviour, (b) `_step_xgb` fallback / hashing, (c) orders double-submit after crash, (d) holiday-Monday calendar through the full ledger + orders path end-to-end. Portfolio tests include a holiday-Monday (Jan 18 2027) week but not the full pipeline flow. |

**BLOCKERs: F01, F02, F03. HIGHs: F04–F12.**

---

## 1. Silent failures

Checked every `except` clause and every `return 0 / 1`.

### FAIL/RISK items

- **F05 — macro silent null.** `src/data/macro.py:96–106`. A single FRED series failure returns a record with `value: null, obs_date: null, error: "..."`; the loop continues; the pipeline never sees it. Package `data_notes` does not surface it. End-to-end, a run where every macro series fails would still be marked "ok" and the agent would just see empty macro fields.
  - **Evidence:** `src/data/macro.py:96-106`.
  - **Workflow outcome:** green.
  - **Proposed fix:** either surface `[m for m in results if m.get('error')]` into `data_notes` and `summary.warnings`, or raise if more than N series failed.

- **F06 — earnings silent null.** `src/data/earnings.py:54`. Same pattern. Full earnings-fetch failure for all 30 tickers would yield an empty `entries:[]` section. The agent is told "Other universe companies have no earnings date in this window" which is **actively misleading** in that failure mode.
  - **Workflow outcome:** green.
  - **Proposed fix:** count `None` returns across the loop and raise if above a threshold (e.g. > 25 of 30), or at minimum append a line to `data_notes`.

- **F07 — fundamentals silent null.** `src/data/package.py:128`. Per-ticker try/except logs only. All-null fundamentals in `package.json` do not raise.
  - **Workflow outcome:** green.
  - **Proposed fix:** same — count failures and raise or surface into `data_notes`.

- **F11 — orders early-0 on closed market.** `src/broker/orders.py:412–414`. Returns 0 silently; no surfaced signal that orders are deferred.
  - **Workflow outcome:** green.
  - **Proposed fix:** write a sentinel file, or echo `{"status":"deferred","reason":"market_closed"}` to the run log so the watchdog can distinguish a deferred run from a successful one.

### PASS items

- `src/pipeline/weekly.py` — the orchestrator catches and records every step error in `summary.errors`, and `weekly_run.yml` sets `continue-on-error: true` **only** to let the commit step run; the next step re-exits non-zero (`weekly_run.yml:118-128`). This is correct and tested in `tests/test_weekly_clean_clone.py`.
- `src/broker/orders.py:438-444` — any strategy raising surfaces as exit code 1, verified in `test_run_returns_nonzero_when_any_strategy_raises`.
- `src/data/prices.py` — Yahoo→Alpaca fallback is logged **and** written to `package_meta.price_source` and into `summary.json`.

## 2. Holidays and calendar simulation

Simulated every Sunday in [2026-12-06, 2027-06-20] with the real `data/calendar.py` + an overridden `now_utc`. Full table:

```
run_date     as_of        as_of_day    entry (monday->session)   entry_open_UTC            flag
2026-12-06   2026-12-04   Fri          2026-12-07                14:30:00                  —
2026-12-13   2026-12-11   Fri          2026-12-14                14:30:00                  —
2026-12-20   2026-12-18   Fri          2026-12-21                14:30:00                  —
2026-12-27   2026-12-24   Thu          2026-12-28                14:30:00                  Fri 2026-12-25 holiday → as_of moved to Thu ✓
2027-01-03   2026-12-31   Thu          2027-01-04                14:30:00                  Fri 2027-01-01 holiday → as_of moved to Thu ✓
2027-01-10   2027-01-08   Fri          2027-01-11                14:30:00                  —
2027-01-17   2027-01-15   Fri          2027-01-18 → 2027-01-19   14:30:00 (Tue)            MLK holiday → entry shifted ✓
2027-01-24   2027-01-22   Fri          2027-01-25                14:30:00                  —
2027-01-31   2027-01-29   Fri          2027-02-01                14:30:00                  —
2027-02-07   2027-02-05   Fri          2027-02-08                14:30:00                  —
2027-02-14   2027-02-12   Fri          2027-02-15 → 2027-02-16   14:30:00 (Tue)            Presidents' Day → entry shifted ✓
2027-02-21   2027-02-19   Fri          2027-02-22                14:30:00                  —
2027-02-28   2027-02-26   Fri          2027-03-01                14:30:00                  —
2027-03-07   2027-03-05   Fri          2027-03-08                14:30:00                  —
2027-03-14   2027-03-12   Fri          2027-03-15                13:30:00                  US DST → open now 13:30 UTC ✓
2027-03-21   2027-03-19   Fri          2027-03-22                13:30:00                  US DST, EU still CET → WAR 14:30
2027-03-28   2027-03-25   Thu          2027-03-29                13:30:00                  Fri 2027-03-26 Good Friday → as_of → Thu ✓
                                                                                           EU DST now live → WAR 15:30 CEST ✓
2027-04-04   2027-04-02   Fri          2027-04-05                13:30:00                  —
...
2027-05-23   2027-05-21   Fri          2027-05-24                13:30:00                  —
2027-05-30   2027-05-28   Fri          2027-05-31 → 2027-06-01   13:30:00 (Tue)            Memorial Day → entry shifted ✓
2027-06-06   2027-06-04   Fri          2027-06-07                13:30:00                  —
2027-06-13   2027-06-11   Fri          2027-06-14                13:30:00                  —
2027-06-20   2027-06-17   Thu          2027-06-21                13:30:00                  Fri 2027-06-18 Juneteenth → as_of → Thu ✓
```

### PASS

- `last_session_before(run_date)` and `first_session_on_or_after(monday)` correctly handle every holiday Friday, Monday, and the DST gap.
- `is_past_next_open`: verified that a backup cron at Mon 03:23 UTC Jan 18 (MLK) correctly reports `False` because the next NYSE session is Tue Jan 19 14:30 UTC.
- `portfolio.returns.weekly_entries` sets each week's `exit_date = next week's entry_date`, so holiday-Monday weeks correctly use an 8-day holding (entry Mon, exit Tue+7).
- Early closes (2026-11-27, 2026-12-24) are before the test window / do not affect the orders path in the test window; the as_of close is the same whether or not the session had an early close.

### RISK

- **F11** (reprised) — on a holiday Monday the orders cron returns 0 silently. Tue's cron picks up, no explicit signal to operator.

## 3. Weekly pipeline vs CLAUDE.md

Verified against the last pilot (`data/weekly/2026-11-29`).

### PASS

- One package per week (`package.json` + `package.sha256`), identical SHA across all variants/runs (`sha=42135aaf0f0…`).
- System prompt text identical between variants (verified via `sha1sum` on the six `request.json` files — web and noweb share a single hash within their variant). System prompt and user message **are identical across variants** (`test_prompt.py` enforces this by construction).
- All placeholders filled (grep for `{…}` in rendered request.json → none).
- `web_search_20260318` with `max_uses: 10` — matches `settings.max_searches`.
- `noweb` request has no `tools` key.
- `n_runs=3` per variant, aggregate ranking present, pairwise Spearman computed.
- Validation rules 1–8 and 7b implemented (`src/agent/validate.py`), tested (10+ unit tests in `tests/test_validate.py`).
- Retry policy: 1 + `max_retries=2` = 3 attempts max, each attempt saved to `attempt_NN_raw.txt` / `attempt_NN_parsed.json`. Rule 7 and 7b stay valid (per spec).
- Fallback: `n_valid_runs < 2` → `fallback_applied=True`, `picks=[]`, summary records `status: "fallback"`, and `broker.orders.process_strategy` writes a ledger with `note: "strategy used fallback – no orders placed, positions held"`.

### FAIL

- **F08** — CLAUDE.md rule 5 calls for "a hash to the log of every variant"; per-run `run.json` does **not** include `package_sha256`. Only `aggregate.json` and `summary.json` carry it.
  - **Evidence:** `src/agent/run.py:352–371` (no `package_sha256` key).
  - **Impact:** when `n_runs=1` (no aggregate) the hash would be missing from the variant-level log.
  - **Fix:** add `"package_sha256": pkg_sha256` to the dict written at line 352 and thread `pkg_sha256` down into `_run_once`.

### Aggregation of 2 of 3 valid runs

`src/agent/run.py:647-663` — when `n_valid >= 2`, aggregates the valid runs only; `pairwise_spearman` is computed only among them. Verified in `tests/test_aggregate.py` (26 tests).

## 4. cost_guard semantics

- `cost_guard_usd: 3.0` is checked **per API attempt** in `src/agent/run.py:249-253`. Exceeding it raises `RuntimeError` from `_one_attempt`, which propagates up through `_run_once` → `run_variant` → `pipeline.weekly`, caught in the agent step and recorded as a failed variant. The `.total_cost_usd` observed on individual attempts in both pilots never exceeded **1.059 USD**, well below 3.0.
- Weekly costs (both variants, all 3 runs):
  - 2026-11-22 — web 2.684 + noweb 0.509 = **3.193 USD**
  - 2026-11-29 — web 2.618 + noweb 0.531 = **3.149 USD**
- **F03 — budget**: mean 3.171 USD/week × 28 weeks ≈ **88.78 USD**. CLAUDE.md states the budget as "ok. 65–70 USD". Overshoot ~27 %. `docs/zmiany_do_planu.md 2026-11-09` records an older estimate of "ok. 105 USD".
  - **Action**: reconcile CLAUDE.md with the realized pilot costs before the test. Either (a) update CLAUDE.md to state ~90 USD and confirm the author is OK with it, or (b) reduce `max_tokens`, `max_searches`, or `n_runs` to bring cost down.

## 5. XGBoost

### FAIL / RISK

- **F01** — `models/xgb_frozen.json` does not exist. Only `models/xgb_provisional.json` is present. `src/pipeline/weekly.py:_pick_model` falls back to provisional if frozen is missing. The provisional meta file explicitly says: *"Trained on all data available on 2026-11-19 for the 2026-11-22 pilot; will be replaced by the frozen model on 2026-11-30."* Today is 2026-12-01 and no replacement exists.
  - **Impact**: the first forward-test week would run on a model trained through 2026-11-06 and labelled "provisional".
  - **Fix**: either (a) train the frozen model (`python src/xgb/predict.py --train-first --model-path models/xgb_frozen.json`) on data through 2026-11-27 (last Friday before test_start), and bump its meta `trained_through` and `git_commit`; or (b) explicitly promote the provisional file to frozen if the author considers it final.

- **F09** — `_step_xgb` records `model_path`, `trained_through`, `git_commit_at_training`, but no SHA-256 of the model binary file loaded. If someone swapped the file without changing the path, there would be no way to detect it after the fact.
  - **Fix**: `xgb_result["model_sha256"] = hashlib.sha256(model_path.read_bytes()).hexdigest()`.

### PASS

- `src/xgb/features.build_asof` uses only data `iloc[: p + 1]` where `p = _pos(idx, as_of)` → strictly ≤ as_of (`src/xgb/features.py:121-123`). Covered by `tests/test_xgb_leakage.py`.
- Cleaned index used everywhere: `build_asof` consumes `bundle.clean_idx` from `build_clean_index` (`src/xgb/features.py:86`).
- Price-source fallback for XGBoost history is recorded to `data/raw/history.source.json` (not silent).
- Prediction uses the same feature code as training (both call `build_asof`); feature column ordering is enforced by `model.predict(X)` with `X = feats[meta["feature_cols"]]` (`src/xgb/predict.py:88`).

## 6. Orders and ledger

### PASS (verified)

- `run_date` selection in `_find_run_dir` + `_latest_incomplete_run_dir` — picks newest `data/weekly/<date>/` with any missing live ledger; tested (`test_latest_incomplete_run_dir_picks_newest_with_missing_live` and five sibling tests).
- Idempotency per strategy: `_has_live_ledger` returns True only if `live=true` is in the file; dry-run files do not block live submissions (`test_live_ledger_blocks_rerun`, `test_dryrun_file_in_weekly_does_not_block_rerun`).
- `_submit` uses `close_position` for `reason=="liquidate"` so a fractional "insufficient qty" rejection does not re-appear (fix from 2026-11-30 incident; tested).
- Partial failure across strategies — each strategy's ledger is written immediately inside `process_strategy`, so a crash in strategy N leaves strategies 1..N-1 idempotent-protected on retry. `run()` returns non-zero if any strategy raised (`test_run_returns_nonzero_when_some_strategy_raises`).
- 100 000 USD start, 25 % weights, fractional shares, `test_start=2026-12-06` exclusion (`portfolio.ledger.run_strategy: include_pilot=False` → `sched.loc[sched.index > cutoff]`), `cost_bps=0` default.
- DIA, 1/N, random (seed=20261110, n=10000) benchmarks implemented and tested.
- IC: Spearman on per-week rankings, `summarize()` returns mean / std / t / hit_rate / n_weeks. Includes unit test with a hand-computed example (`test_ic_five_stock_example_rho_0_8`).
- `aggregate_runs` picks and pairwise Spearman tested.

### RISK

- **F10** — orders may double-submit if the Python process is killed mid-strategy. Submitted orders exist on Alpaca; snapshot on retry sees an unstable state and may issue additional notional orders. Bounded (paper account, min_notional=5 USD) but not zero.
  - **Fix**: write a partial-ledger file **before** the first `_submit` call (with `partial: true`) and update it after each submission; on retry, treat the partial ledger as "needs_reconciliation" rather than re-running the full plan from scratch.
- **F11** — holiday Monday → market closed → silent 0; no watchdog for Tue.

## 7. Reproducibility from the repository alone (July 2027)

### RISK (F04)

Weekly dir contains:

```
data/weekly/<Sunday>/
  package.json       ← last_close + change_%, NO raw opens, NO dividends
  package_meta.json  ← retrieval timestamp, source labels
  package.sha256
  summary.json       ← picks per strategy, cost, SHA
  claude_web/…       ← responses, aggregate.json
  claude_noweb/…
  xgb/prediction.json
  orders/<strategy>.json  ← live Alpaca fills (actual price)
```

Weekly TOTAL returns (CLAUDE.md spec) need:
- `Open[entry_date, t]` and `Open[exit_date, t]` for each of 30 universe tickers + DIA.
- Cash dividends with ex-date in `(entry_date, exit_date]`.

Neither raw opens nor dividends are archived weekly. `data/raw/` is gitignored
(`.gitignore:16`); it is rebuilt from Yahoo at test start. In July 2027 the
analysis would re-download Yahoo history and recompute returns.

**Why this is risky:**
- Yahoo retroactively adjusts prices after corporate actions discovered or
  corrected months later. For splits the adjustment is scale-invariant, so
  Open/Open **ratios** stay the same — but for **spin-offs** not yet in
  `config/corporate_actions.yaml`, Yahoo's retroactive adjustment differs
  from the "replace stock return with DIA" rule the code applies.
- yfinance occasionally backfills missing dividend rows; small changes in
  dividend series retroactively shift reported TR.
- If a ticker is delisted / changes symbol, Yahoo may stop serving history.

**Proposed weekly snapshot** (append-only, tiny):

```
data/weekly/<Sunday>/snapshot_ohlcv.json
  {
    "as_of":      "2026-12-04",
    "entry_date": "2026-12-07",
    "exit_date":  "2026-12-14",   # populated on the NEXT Sunday
    "opens":      { "AAPL": 358.54, "AMGN": …, "DIA": 507.60 },
    "dividends_in_window": { "T-mobile-not-here-but-example": 0.74 }
  }
```

Easier variant: a single parquet `data/weekly/<Sunday>/snapshot.parquet`
holding opens for `entry_date` (from this Sunday's package) and backfilled
opens/dividends on the next Sunday run (so each week's file is sealed one
week later). Size: 32 tickers × 4 numbers × 28 weeks ≈ a few KB. **Highly
recommended** before 2026-12-06.

## 8. Append-only rule

Scanned every `write_text`, `rmtree`, `shutil.move` and `remove` call in `src/`.

### PASS

- `pipeline.weekly.run_week` writes everything to a tempdir, then `shutil.move`s to `data/weekly/<date>` **only** if the final dir does not already exist; else diverts to `data/failed/` (`weekly.py:338-345`). Never overwrites an existing weekly dir.
- `data/scratch/` and `data/raw/` are both in `.gitignore`.
- `broker.orders._has_live_ledger` prevents re-submission for a strategy that already has a `live: true` ledger file (tested).
- Dry-run ledgers land under `data/scratch/orders_dryrun/<date>/` only; never in `data/weekly/`.

### RISK (F15)

- If a prior run left `data/weekly/<date>/` with `status != ok` for at least one strategy, `_already_complete` returns False → pipeline reruns → on success tries to move into `data/weekly/<date>/` → directory already exists → diverts to `data/failed/<date>_<stamp>_duplicate/`. The *original partial* dir stays in place; the *fresh correct* run is buried. The orders flow and the watchdog both look at the original.
  - **Fix**: on retry success, either (a) refuse to proceed if `data/weekly/<date>/` exists and ask the operator to intervene, or (b) do not allow a non-all-ok run to land in `data/weekly/<date>/` in the first place (already the case — so where does the problem come from? From a pilot-era run that landed there before this rule was added, if any).

## 9. Secrets

### PASS (F20)

- `git log --all -p` grepped for `sk-ant-…`, `github_pat_…`, Alpaca key shapes (`PK[A-Z0-9]{18}`, `SK[a-zA-Z0-9]{40}`), FRED-ish keys, and bare `(api_key|secret|token|password)\s*=\s*[^$]` → only source-code references to env var names, no literal secrets.
- `git ls-files .env` → empty. `.env` is under `.gitignore` (line 2) with the broader `.env.*` rule, exception `!.env.example`.
- No `print()` or `logger.info()` call in `src/` includes an env-var value. All uses of `os.getenv` are compared with `None` only.

### LOW

- `.env` sits in the repo root with 644 permissions. Consider `chmod 600 .env`.

## 10. Workflows and scheduling

### FAIL

- **F12** — `monday_orders.yml` env block references 6 Alpaca secrets, but there is no documentation listing *which GitHub Secrets must exist*. `.env.example` has the local names. Operator cannot grep one place to verify completeness.
  - **Fix**: a one-screen `docs/github_secrets.md` listing every secret name referenced by every workflow.

### PASS

- All three workflows set an explicit `timeout-minutes` (45 / 15 / 5). Correct for the expected work.
- `weekly_run` uses `concurrency: group: weekly_run, cancel-in-progress: false` — a second trigger waits rather than aborts an in-flight run.
- `monday_orders` uses `concurrency: group: monday_orders, cancel-in-progress: false` — correct (two overlapping runs would be the exact race the live-ledger idempotency guard is there to prevent).
- `watchdog` fires three times Monday morning, each runs `scripts/check_summary.py` against `data/weekly/<previous Sunday>/summary.json`. Non-zero exit → GitHub emails the repo owner on job failure.
- `weekly_run.yml:94-101` correctly re-fails the job after the `continue-on-error` pipeline step — any pipeline failure surfaces even after artefacts are committed. Regression test: `tests/test_weekly_clean_clone.py`.
- `--allow-late` guard: `is_past_next_open` + `late and not allow_late` → `return 2` (refuse). Not reachable from the scheduled cron paths (the Sun 17:37 UTC and Mon 03:23 UTC runs are both before any next NYSE open).

### RISK

- **F19** — the in-repo crons for `monday_orders` (52 14, 37 16, 41 18 UTC) and the external-scheduler recommended times (16:05, 18:05, 20:05 Warsaw ≈ 15:05, 17:05, 19:05 UTC in winter) differ. Not a bug — but both are armed and no comment explains which is primary.

## 11. Hardcoded dates and stale values

### FAIL

- **F02** — `config/universe.yaml` still has:
  ```
  status: draft
  verification_date: "2026-11-04"
  freeze_date: "2026-12-04"
  freeze_note: "Re-verify against official DJIA/DIA holdings on 2026-12-04 before freezing"
  ```
  → `package.meta.universe_version = "draft"` goes into every agent request.
  → `data_notes[0] = "Universe: Dow Jones Industrial Average constituents as of 2026-11-04. Alphabet (GOOGL) replaced Verizon (VZ) on 2026-06-29."`
  - **Fix on or after 2026-12-04**: verify the DJIA composition against SSGA holdings for that date, update `status: frozen`, bump `verification_date`, and drop the `freeze_note`.

### LOW

- `src/xgb/dataset.py:83,178` — default `end: date(2026,10,31)`. Harmless for re-runs of `build_panel` (deliberately leaves out the test window). If re-used after the test to rebuild the training panel, will need bumping.
- `src/xgb/fetch_history.py:41` — `start: str = "2015-01-01"`. Fine.
- Docstring and comment date references (2026-11-18, 2026-11-19, 2026-11-20, etc.) are historical — not runtime bugs.

## 12. Documentation vs code discrepancies

| Discrepancy | Detail |
|-------------|--------|
| **F17** | `docs/plan_pracy_v5.md:138` lists sector as an XGB feature; code dropped it 2026-11-10 (per `zmiany_do_planu.md`). |
| **F18** | `src/xgb/features.py:21` docstring says `sector categorical … dummified in dataset.py`; neither `FEATURE_COLS` nor `dataset.py` includes it. |
| — | `src/xgb/features.py:9` says features "built on Friday"; after a holiday Friday the Thursday close is used — the sentence is approximately right but imprecise. |
| — | `docs/zmiany_do_planu.md 2026-11-09` estimates total cost at ~105 USD; CLAUDE.md says 65–70 USD. Pilot evidence (F03) ≈ 90 USD. Needs reconciliation. |

## 13. Missing tests

Critical paths from §1–§8 without a test:

- **F21a** — No test asserts that a fully-failed macro fetch surfaces into `data_notes` / `summary.warnings` (point F05 relies on manual review).
- **F21b** — No test for `_step_xgb` behaviour when the frozen model file was **tampered** between training and loading (we don't currently verify the binary).
- **F21c** — No end-to-end orders test covering the crash-between-submits path (F10). `test_run_returns_nonzero_when_some_strategy_raises` covers a strategy raising **before** any submission.
- **F21d** — No test for the end-to-end weekly → orders pipeline on a holiday Monday (there is `test_portfolio.py` with mondays Jan 18 & 25 2027, but it only exercises the ledger — not the broker's `_market_is_open` early-exit nor the Tuesday re-fire).
- **F21e** — No test that `_already_complete` returns False when a run dir contains any `fallback` strategy, which is the current behaviour (`st.get("status") == "ok"` — so fallback blocks the short-circuit → rerun → divert to `data/failed/<…>_duplicate/`). Worth pinning.

Existing coverage is otherwise strong: 102 tests pass in 3.4 s, covering package checks, validate rules 1–8/7b, aggregate, calendar as_of strictness, prompt identity, order rebalance arithmetic, XGB leakage, and clean-clone pipeline init.

---

## Appendix — what I did and did not do

- Did not call any external API. Did not submit any Alpaca order, did not call `client.get_account()` or `get_clock()`, did not run `fetch_history --force`, did not modify any file in `data/weekly/` or `data/raw/`.
- Ran `pytest` once (read-only; 102 passed).
- Ran calendar/schedule simulations using the real `src/data/calendar.py` under in-process `now_utc` overrides.
- Grepped the full git history (`git log --all -p`) for secret shapes.
- Read every workflow, every file in `src/pipeline`, `src/agent`, `src/broker`, `src/data`, `src/portfolio`, `src/xgb`, and the config, prompts, and tests directories.
