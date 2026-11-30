# Pilot 2 review — run_date 2026-11-29

Read-only audit of `data/weekly/2026-11-29/`. No code, configs, prompts or
data were modified by this report.

## 1. Folder placement and contents

`data/weekly/2026-11-29/` — i.e. the pipeline succeeded end-to-end and did
not fall back to `data/failed/`. `summary.json` reports `phase: "pilot"`,
`mode: "production"`, `late_run: false`, `errors: []`, `warnings: []`.

Top-level files

```
data/weekly/2026-11-29/
├── package.json
├── package.sha256
├── package_meta.json
├── summary.json
├── claude_web/
│   ├── aggregate.json
│   ├── report.md
│   ├── run_1/   (10 files)
│   ├── run_2/   (10 files)
│   └── run_3/   (10 files)
├── claude_noweb/
│   ├── aggregate.json
│   ├── report.md
│   ├── run_1/   (10 files)
│   ├── run_2/   (10 files)
│   └── run_3/   (10 files)
└── xgb/
    └── prediction.json
```

Each `run_i/` holds `attempt_01_parsed.json`, `attempt_01_raw.txt`,
`request.json`, `response.json`, `run.json`, `searches.json`,
`report.md`, `thinking_summary.txt`, `validation.json` (10 files total
with the parsed and raw variants).

## 2. Per-run metadata (6 agent runs)

All six runs passed validation on the **first attempt**; no retries.
Model id returned by the API in every run: `claude-opus-5-5`
(matches `config/settings.yaml:model`).

| Run                 | Attempts | Retries | Input tok | Output tok | Web searches | Cost USD |
|---------------------|---------:|--------:|----------:|-----------:|-------------:|---------:|
| claude_web/run_1    |        1 |       0 |   110 649 |     11 693 |           10 |   0.7765 |
| claude_web/run_2    |        1 |       0 |   113 461 |     11 421 |           10 |   0.7823 |
| claude_web/run_3    |        1 |       0 |   179 124 |     12 116 |           10 |   1.0588 |
| claude_noweb/run_1  |        1 |       0 |     9 653 |      7 431 |            0 |   0.1872 |
| claude_noweb/run_2  |        1 |       0 |     9 653 |      7 003 |            0 |   0.1787 |
| claude_noweb/run_3  |        1 |       0 |     9 653 |      6 334 |            0 |   0.1653 |

Rule 7 (web-type source in `claude_noweb`): **0 violations** across all
three no-web runs. `n_sources` = 1 in each (the frozen `data_package`
entry), all of type `data_package`.

Rule 7b (web source dated after `run_date`): **0 violations** across all
three `claude_web` runs. Each web run declared 14 sources (1 data_package
+ 13 web). Latest `published_date` in any web run ≤ 2026-11-29.

## 3. Weekly cost vs. pilot 1

| Variant         | Pilot 1 (2026-11-22) | Pilot 2 (2026-11-29) |      Δ |
|-----------------|---------------------:|---------------------:|-------:|
| claude_web      |              2.6839 |              2.6175 | −0.066 |
| claude_noweb    |              0.5089 |              0.5312 | +0.022 |
| **Total**       |              **3.19** |              **3.15** | **−0.04** |

XGBoost incurs no API cost (listed as `null` in both summaries).

Essentially flat week-over-week. `claude_web/run_3` used ~1.6× the input
tokens of the other two web runs (179 k vs. 111–113 k), driving its cost
to $1.06; the other five runs sit at their pilot-1 levels.

## 4. Picks, aggregated picks and within-variant pairwise Spearman

Per-run picks (positions 1–4 in each run’s ranking)

| Variant       | run_1               | run_2               | run_3               |
|---------------|---------------------|---------------------|---------------------|
| claude_web    | GOOGL, NVDA, GS, AMZN | TRV, PG, KO, JNJ  | GOOGL, MSFT, AMZN, GS |
| claude_noweb  | NVDA, GOOGL, MSFT, CAT | GOOGL, GS, NVDA, AMZN | TRV, WMT, V, PG |

Aggregated picks (from `aggregate.json`, mean rank across 3 runs → re-ranked)

* **claude_web**: GOOGL, AMZN, JPM, MSFT
* **claude_noweb**: GOOGL, TRV, JPM, NVDA

Pairwise Spearman rho of the three runs within each variant
(from `aggregate.json → pairwise_spearman`)

| Pair                     | claude_web | claude_noweb |
|--------------------------|-----------:|-------------:|
| run_1 vs run_2           |     −0.321 |       +0.961 |
| run_1 vs run_3           |     +0.939 |       −0.588 |
| run_2 vs run_3           |     −0.128 |       −0.528 |
| **mean**                 | **+0.164** |   **−0.052** |

Within-variant stability is noticeably worse than pilot 1. In each
variant exactly two of the three pairs are negative; the aggregated
picks still coincide on three names (`GOOGL`, `JPM`, and one high-beta
tech) because mean-rank aggregation is robust to one outlier run.

## 5. Mean-score (centring) and alphabetical-order bias

Mean score should be close to 0 if the agent centres its −5…+5
ratings. Spearman(rank, alphabetical position) should be ~0 if the agent
does not use alphabetical order as a ranking heuristic.

| Run                | Mean score | ρ(rank, alpha) |
|--------------------|-----------:|---------------:|
| claude_web/run_1   |      +0.00 |         +0.406 |
| claude_web/run_2   |      −0.03 |         −0.281 |
| claude_web/run_3   |      −0.03 |         +0.402 |
| claude_noweb/run_1 |      +0.00 |         +0.289 |
| claude_noweb/run_2 |      +0.00 |         +0.362 |
| claude_noweb/run_3 |      +0.00 |         −0.331 |

Centring is essentially perfect (all means within ±0.04 of zero).
Alphabetical bias looks noisy but present: five of six runs show
|ρ| ≥ 0.28 and four of six are positive. Not strong enough to flag as
a bug — a run-level |ρ| ≤ 0.1 would be a tighter signal — but worth
watching in the test phase.

## 6. `data_issues` reported by the agent (verbatim) — real vs. misunderstanding

Legend: **R** = real issue in the package / metadata; **D** = package
behaves as designed, agent is describing a known characteristic; **M** =
misunderstanding or unverifiable.

### claude_web/run_1 (8 issues)

1. “The 1w change appears to be measured over 5 trading sessions from the Nov 19 close, not from Nov 20, because of Thanksgiving. Checks: CAT 561.74 vs 537.37 on Nov 19 (W13 and price history) and GS 812.87 vs about 847 implied (W6). The window therefore includes the Nov 20 crash day, so it understates the calendar-week rebound for names that sold off that day.” — **R (methodological)**. `src/data/package.py:293,312` computes `change_1w_pct` as `_pct(..., as_of_pos, 5)`, i.e. 5 trading bars back. On Thanksgiving week 5 bars back from Fri Nov 27 lands on Thu Nov 19, giving an 8-calendar-day window. Implied base from `CAT last_close 561.74 / 1.04535 = 537.37` confirms Nov 19. Not a coding bug but the “1w” label is misleading in holiday weeks.
2. “NVDA's 1w change of +3.1% and 1m change of -30% look odd next to reports of a >30% one-day gain on Nov 23 … I could not independently verify the Nov 27 close of 150.49.” — **M**. The package reports what Yahoo returns; the agent cannot verify Nov 27 from web, so this is a research note, not a package defect.
3. “CRM's earnings date is marked unverified in the package. Web sources confirm Dec 2 after the close (W1, W7).” — **D**. `earnings.entries[].status = "unverified (Yahoo)"` is the designed label per `docs/zmiany_do_planu.md` 2026-11-05.
4. “HON's P/E and market cap are missing because of the spin-off, which limits comparison.” — **D**. `data_notes` explicitly says “HON: P/E and market cap omitted – trailing figures not comparable after the 2026-06-29 spin-off.”
5. “MRK's trailing P/E of 142.75 is likely distorted by one-off charges and is not comparable.” — **D**. `MRK.pe_trailing = 142.75` is what Yahoo returns; package reports it faithfully, agent’s caveat is a judgment call.
6. “Macro data has lags: CPI is through Oct 2026 only, Treasury yields are as of Nov 25 and the USD index as of Nov 20.” — **D**. These are the native observation frequencies of the FRED series.
7. “universe_version is marked 'draft'.” — **R (metadata)**. `meta.universe_version = "draft"`. CLAUDE.md freezes the universe on 2026-11-30; the flag should flip to `frozen` for the first `run_date` ≥ test_start = 2026-12-06. Not a bug *now* but a scheduled follow-up.
8. “Media accounts of the Dow's weekly gain differ (about 3.4% to over 5%). The package's DIA +3.4% matches Yahoo Finance (W3).” — **D**. Confirms the DIA calculation against Yahoo; no defect.

### claude_web/run_2 (6 issues)

1. 1-week window note — same as web/run_1#1. **R (methodological)**.
2. HON missing P/E / market cap. **D**.
3. MRK P/E 142.75 distortion. **D**.
4. CRM earnings unverified. **D**.
5. Macro observation-date mix (CPI Oct, yields Nov 25, USD index Nov 20, no labour-market series although payrolls on Dec 4). **D** for the first part. The second part — no `payrolls` in macro — is a design choice (`DFEDTARU/CPIAUCSL/DGS2/DGS10/DTWEXBGS` only), reasonable to re-evaluate before test_start.
6. `meta.universe_version` = draft. **R (metadata)**, same as web/run_1#7.

### claude_web/run_3 (7 issues)

1. 1-week window starts Nov 19. **R (methodological)**, same as web/run_1#1.
2. “DIA last_close is 507.60 versus 507.75 reported by W5, a small discrepancy.” — **M**. $0.15 (0.03%) — within normal Yahoo-vs.-exchange reporting noise; not a package defect.
3. MRK P/E 142.75 distorted. **D**.
4. HON 1-quarter change spans the 2026-06-29 spin-off and may be distorted. — **R (methodological, minor)**. `change_1q_pct` is computed from the clean (DIA-substituted) index per `docs/zmiany_do_planu.md` 2026-11-05, so the economic concern is largely addressed, but the package does not surface this fact to the agent. Worth a one-line note in `data_notes`.
5. `meta.universe_version` = draft. **R (metadata)**.
6. “The USD broad index observation (2026-11-20) is a week older than the other data.” — **D**. DTWEXBGS is weekly.
7. CRM earnings unverified. **D**.

### claude_noweb/run_1 (7 issues)

1. MRK P/E outlier. **D**.
2. HON P/E / market cap null, dividend yield may not be comparable. **D**.
3. Treasury yields and USD index older than as_of. **D**.
4. CPI observation Oct 2026, lagged ~2 months. **D**.
5. CRM earnings unverified. **D**.
6. `meta.universe_version` draft. **R (metadata)**.
7. “GOOGL replacing VZ and the HON spin-off share the same date (2026-06-29). This is possibly correct but worth verifying.” — **D**. Documented in `docs/zmiany_do_planu.md` 2026-11-04 and `config/corporate_actions.yaml`; both events really did land on 2026-06-29 (DIA composition change + HON Aerospace spin-off).

### claude_noweb/run_2 (7 issues)

1. MRK P/E 142.75 anomalous. **D**.
2. “JNJ trailing P/E of 41.56 and WMT trailing P/E of 48.24 are unusually high and may reflect one-off items.” — **M**. Package reports Yahoo figures (`JNJ.pe_trailing = 41.56`, `WMT.pe_trailing = 48.24`); whether they reflect charges is an interpretive claim, not a data defect.
3. HON market cap and P/E null; spin-off date coincides with GOOGL/VZ change. **D**.
4. CRM earnings unverified. **D**.
5. `meta.universe_version` draft. **R (metadata)**.
6. Macro lags. **D**.
7. “No web search was available this session, so there is no company news or macro calendar verification.” — **M**. By design (`claude_noweb` has no `web_search` tool); not a bug.

### claude_noweb/run_3 (6 issues)

1. `universe_version` draft. **R (metadata)**.
2. HON P/E / market cap null. **D**.
3. Earnings calendar only Yahoo, unverified, only CRM in window. **D**.
4. Treasury / USD / CPI observation-date mix. **D**.
5. MRK P/E 142.75 outlier. **D**.
6. No web search (variant-by-design). **M**.

### Net

* One real methodological quirk, reported by 3/3 web runs:
  `change_1w_pct` uses 5 trading bars, which widens the 1w window to
  Nov 19→27 (8 calendar days) during Thanksgiving week. Decision for
  the main study: leave as-is but document in Chapter 3.
* One metadata item, reported by 6/6 runs: `meta.universe_version`
  still reads `"draft"`. Schedule: flip to `"frozen"` once the universe
  freeze is effective (after 2026-11-30).
* Everything else is either designed behaviour (**D**) or an agent
  interpretation/limitation (**M**).

## 7. Package SHA-256 identical across all 6 run logs

`data/weekly/2026-11-29/package.sha256`:

```
42135aaf0f0f07435983ca38a3ae5531d265741e19f2fda23a688f11bbd2db02
```

Exact string found in `request.json` of all 6 runs
(claude_web × 3 + claude_noweb × 3). All runs read the same package
file — zasada 2 (CLAUDE.md § „Zasady, których zawsze pilnujesz").

## 8. XGBoost forecast

`data/weekly/2026-11-29/xgb/prediction.json` present. Fields:

* `model_path`: `models/xgb_provisional.json`
* `model_status`: `provisional`
* `trained_through`: `2026-11-06`
* `git_commit_at_training`: `491679309039b31c15c6bdde085b853c9f043ddb`
* `as_of`: `2026-11-27`
* Picks: `CRM, CAT, GOOGL, BA`

Model file exists on disk at `models/xgb_provisional.json` with
companion metadata `models/xgb_provisional.meta.json`.

## 9. Monday 2026-11-30 weekly_run fires (00:19 and 06:10)

Early-exit mechanism: `src/pipeline/weekly.py:126 _already_complete()`
checks that `data/weekly/<run_date>/summary.json` exists and all
`strategies[*].status == "ok"`. When true,
`src/pipeline/weekly.py:208–209` logs

```
data/weekly/<run_date> already complete – nothing to do
```

and returns exit code `0` **before** any step runs — so no package build,
no API calls, no writes.

Evidence from the repo: `git log --since=2026-11-29 --until=2026-12-01`
contains exactly one commit, `4600e00 2026-11-29 17:47:12 +0000 Weekly
run 2026-11-29`. There are no commits dated 2026-11-30, i.e. neither the
00:19 nor the 06:10 run modified `data/weekly/2026-11-29/`. The
`summary.json` present in the tree has all three strategies at
`status=ok`, which is exactly the condition that triggers the shortcut,
so both Monday fires exited at `weekly.py:209` without touching the
folder.

## 10. `test_start = 2026-12-06` enforcement

`config/settings.yaml:46` (approx.):

```yaml
test_start: 2026-12-06
```

Loaded via `src/portfolio/__init__.py:14 load_test_start()`.

Exclusion is applied at the two consumers that produce the thesis’
headline numbers (`include_pilot` defaults to **False** in both):

* **Ledger / strategy returns** — `src/portfolio/ledger.py:138–151`
  (`run_strategy(..., include_pilot: bool = False, ...)`):
  ```python
  if not include_pilot:
      cutoff = pd.Timestamp(load_test_start())
      sched = sched.loc[sched.index > cutoff]
  ```
  Schedule is indexed by `entry_date`; `>` excludes any week whose
  entry Monday is on-or-before `test_start`.

* **Weekly rank IC** — `src/portfolio/ic.py:41–58`
  (`weekly_rank_ic(..., include_pilot: bool = False, ...)`):
  ```python
  cutoff = None if include_pilot else pd.Timestamp(load_test_start())
  ...
  if cutoff is not None and entry <= cutoff:
      continue
  ```

Both pilot weeks are excluded by this filter:

| run_date   | entry (Mon) | entry > 2026-12-06? | Included? |
|------------|-------------|--------------------:|----------:|
| 2026-11-22 | 2026-11-23  | False               | No (pilot) |
| 2026-11-29 | 2026-11-30  | False               | No (pilot) |
| 2026-12-06 | 2026-12-07  | True                | Yes (first test week) |

`src/portfolio/returns.py` does **not** filter by `test_start` — it
builds the full weekly return table — but no thesis-level statistic
reads from it without going through `run_strategy` or `weekly_rank_ic`
first, so pilot leakage into the headline numbers is prevented.

`src/pipeline/weekly.py:273–279` additionally stamps `summary.json`
with `phase: "pilot" | "test"` based on the same cutoff, which is what
makes the pilot-2 summary read `"phase": "pilot"`.

Implementation **is** in place; no fix required.

---

End of pilot 2 review.
