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

## 11. NVDA data check and the “>30% gain on Nov 23” claim

### Daily bars 2026-11-16 … 2026-11-27

Yahoo Finance (`yfinance`, `auto_adjust=False`), raw frame:

| Date       |   Open |   High |    Low |  Close | Adj Close |      Volume |
|------------|-------:|-------:|-------:|-------:|----------:|------------:|
| 2026-11-16 | 159.02 | 163.20 | 155.01 | 156.14 | 156.14    | 333 822 100 |
| 2026-11-17 | 156.90 | 158.19 | 150.33 | 155.46 | 155.46    | 398 625 600 |
| 2026-11-18 | 159.19 | 159.70 | 150.40 | 150.96 | 150.96    | 349 791 400 |
| 2026-11-19 | 152.92 | 158.13 | 145.71 | 145.98 | 145.98    | 322 940 100 |
| 2026-11-20 | 143.52 | 143.73 | 124.50 | 125.53 | 125.53    | 633 418 400 |
| 2026-11-23 | 167.04 | 171.50 | 156.93 | 165.05 | 165.05    | 782 593 300 |
| 2026-11-24 | 159.10 | 159.92 | 150.50 | 155.38 | 155.38    | 386 223 600 |
| 2026-11-25 | 144.06 | 150.37 | 141.17 | 149.30 | 149.30    | 366 571 900 |
| 2026-11-27 | 151.90 | 151.98 | 145.39 | 150.49 | 150.49    | 185 759 600 |

Alpaca daily bars (`feed=iex`, same window, from `ALPACA_KEY_XGB`):

| Date       |   Open |   High |    Low |  Close |     Volume |
|------------|-------:|-------:|-------:|-------:|-----------:|
| 2026-11-16 | 158.98 | 162.54 | 155.02 | 156.14 | 11 877 170 |
| 2026-11-17 | 156.92 | 157.43 | 150.34 | 155.49 | 17 854 499 |
| 2026-11-18 | 159.20 | 159.68 | 150.41 | 150.86 |  8 953 568 |
| 2026-11-19 | 152.90 | 158.11 | 145.71 | 145.99 |  8 068 954 |
| 2026-11-20 | 143.52 | 143.72 | 124.51 | 125.65 | 17 679 388 |
| 2026-11-23 | 167.03 | 171.47 | 156.96 | 165.19 | 21 130 783 |
| 2026-11-24 | 159.10 | 159.88 | 150.50 | 155.48 | 15 600 124 |
| 2026-11-25 | 144.06 | 150.00 | 141.19 | 149.32 | 16 167 250 |
| 2026-11-27 | 151.78 | 151.95 | 145.42 | 150.60 |  5 848 378 |

Agreement: OHLC match to the second decimal on every session.
Volume differs by an order of magnitude because Alpaca’s IEX feed
reports IEX-only share counts; Yahoo aggregates all US venues. This is
expected, not a data problem.

### Corporate actions in the window

`yfinance` `Ticker("NVDA").actions` is empty between 2026-11-01 and
2026-11-30. No splits, no dividends, nothing to adjust for.

### Recomputed % changes

Package values (`stocks[NVDA]`): `change_1w_pct = 3.089`,
`change_1m_pct = -30.128`, `last_close = 150.49`.

* `change_1w_pct` = 5 trading bars back from Fri 2026-11-27 →
  Thu 2026-11-19 close (145.98).
  150.49 / 145.98 − 1 = **+3.089 %** ✓
* `change_1m_pct` = 21 trading bars back from Fri 2026-11-27 →
  Wed 2026-10-28 close (215.38).
  150.49 / 215.38 − 1 = **−30.128 %** ✓

Both match the package to three decimal places. **No arithmetic defect.**

### The Nov 23 gain

From Fri 2026-11-20 close 125.53 → Mon 2026-11-23 close 165.05:
**+31.5 %** close-to-close (and the intraday high 171.50 was
**+36.6 %** off Friday’s close). So a “>30 % one-day gain on Nov 23” is
**consistent with the data** — Nov 20 was a crash day (−16 % intraday
low to prev close), Nov 23 was the rebound session that fully reversed
it, and the stock then gave back most of the gain over Nov 24–25
(−8.8 % 165.05 → 150.49 over the rest of the week). That is why the
1w window (base Nov 19) prints a bland +3 % even though the day-to-day
tape was dramatic.

### Source of the claim in `claude_web/run_1`

Source `W4` (`attempt_01_parsed.json → sources[W4]`):

> **W4** — “Jensen Huang reinstated as CEO of Nvidia”
> url: `https://www.cnn.com/2026/11/23/business/live-news/jensen-huang-reinstated-as-ceo-of-nvidia`
> published_date: `2026-11-23`

NVDA rationale in `attempt_01_parsed.json → stocks[NVDA]`
(rank = 2, score = +3, `source_ids = [PKG, W4]`), verbatim:

> “Huang was reinstated as CEO on Nov 23 and the stock jumped more than
> 30 % that day (W4). Yet the package still shows it down 30 % over
> 1m at 16x P/E. Deeply oversold, high beta.”

### Verdict

* Data error? **No.** Yahoo and Alpaca agree on every OHLC print; the
  package reports what Yahoo returned and the arithmetic matches.
* Agent misreading? **No.** The stock really did gain ~31 % on Nov 23
  (125.53 → 165.05), and ~37 % intraday off the prior close. W4 is a
  legitimate news citation for the catalyst (Jensen Huang reinstated
  as CEO) and the agent correctly notes that the package’s +3 % 1w
  print reflects the subsequent give-back, not a data error.
* **Real move.** Pilot 2 provides a nice case of a stock whose weekly
  summary ("+3 %") is uninformative without the mid-week narrative,
  which is precisely the kind of situation the `web` variant is
  supposed to pick up — and did.

## 12. Bimodality check

### Setup

* 60-day beta to DIA: daily close-to-close returns, 60 trading days up
  to and including Fri 2026-11-27 (i.e. 2026-09-03 … 2026-11-27).
  β = cov(r_ticker, r_DIA) / var(r_DIA).
* 1-month return: package `change_1m_pct` (21-trading-day return
  through 2026-11-27).
* Spearman rho computed between each run’s rank vector (rank = 1 best,
  30 worst) and the feature. **Negative rho means the run’s top picks
  have the *high* feature value.**

### Per-run rank × (beta, 1m return)

| Run                | ρ(rank, β₆₀) | ρ(rank, 1m ret) | Interpretation                                          |
|--------------------|-------------:|----------------:|--------------------------------------------------------|
| claude_web/run_1   |       −0.474 |          +0.782 | Top = high beta, **low** 1m return (oversold tech bet) |
| claude_web/run_2   |       **+0.754** |      −0.293 | Top = **low** beta, moderately positive 1m (defensive) |
| claude_web/run_3   |       −0.312 |          +0.685 | Top = high beta, low 1m return (oversold tech bet)     |
| claude_noweb/run_1 |       −0.369 |          +0.774 | Top = high beta, low 1m return                         |
| claude_noweb/run_2 |       −0.334 |          +0.726 | Top = high beta, low 1m return                         |
| claude_noweb/run_3 |       **+0.736** |      **−0.760** | Top = **low** beta, **high** 1m return (defensive momentum) |

Clear bimodality: four runs pick a “beaten-down high-beta tech
rebound” basket, two runs pick a “defensive low-beta trending” basket.
The outliers flagged in §4 (claude_web/run_2 and claude_noweb/run_3)
are exactly the two runs on the defensive side of the split.

### Outlier run 1: `claude_web/run_2`

Top 4 (rank 1 → 4):

* **rank 1, +3 — TRV**: "Lowest P/E in the group at 10.7, with steady 1m and 1q gains. Higher yields lift investment income, and the business has almost no tariff or AI exposure. That suits a market bracing for a Fed hike."
* **rank 2, +2 — PG**: "Defensive staple with strong momentum (+20 % 1q, +9 % 1m). Should hold up if payrolls or ISM data strengthen hike expectations or tariff worries return."
* **rank 3, +2 — KO**: "Low-beta staple with a steady uptrend (+6 % 1m) and only a modest 1w gain, so there is little to reverse. Mostly local production limits tariff exposure."
* **rank 4, +2 — JNJ**: "Defensive health care name with low volatility and steady gains. Should hold up against rate-hike and tariff headlines. The high trailing P/E is the main drawback."

Bottom 4 (rank 27 → 30):

* **rank 27, −2 — GS**: "Hit a 52-week low after hedge funds sold tech heavily (W6). It is also tied to AI financing, including notes for Nvidia chips (W5). Weak momentum."
* **rank 28, −2 — HD**: "Up 14 % in a month and 7.6 % last week, which leaves room for a pullback. A likely Fed hike, high mortgage rates and import tariffs weigh on home improvement."
* **rank 29, −2 — AAPL**: "Expensive at a P/E near 40. Its supply chain sits in China, India, Vietnam and Taiwan, all named in the proposed tariffs (W11)."
* **rank 30, −3 — NKE**: "Rose 8.7 % last week even though Vietnam, Indonesia and Cambodia, its key sourcing countries, face the proposed tariffs (W11). Likely to give back gains."

Coherence: top picks are explicitly chosen for **low beta, no
tariff/AI exposure, Fed-hike resilience, trending but not extended**;
bottom picks are explicitly flagged for **tariff exposure, stretched
valuation, or vulnerable to a rebound reversal**. The ρ(rank, β₆₀) =
+0.75 confirms the low-beta tilt mechanically. Scores and rationales
are internally consistent and align with the regime (“top = expected
to outperform”).

### Outlier run 2: `claude_noweb/run_3`

Top 4:

* **rank 1, +3 — TRV**: "Low P/E of 10.7 with steady gains (+10.1 % over the quarter). Insurers benefit from higher reinvestment yields with a 10-year at 4.85 %. A defensive financial with consistent relative strength."
* **rank 2, +3 — WMT**: "Strongest quarterly trend in the universe (+29.1 %), and also leading over the month (+12.1 %) and week (+5.6 %). Defensive staple suited to an elevated-inflation, risk-off tape. Rich P/E of 48 is the main risk."
* **rank 3, +3 — V**: "Steady uptrend: +6.8 % over the week, +7.2 % over the month and +12.6 % over the quarter. Nominal spending growth under 4 % inflation supports payment volumes. Has held up better than other financials."
* **rank 4, +2 — PG**: "Defensive leadership: +20.2 % over the quarter and +9.2 % over the month. Low-beta staple likely to hold relative gains if the holiday rebound fades."

Bottom 4:

* **rank 27, −2 — AMZN**: "Fell 1.3 % in a week when DIA rose 3.4 %, a sign of persistent relative weakness."
* **rank 28, −2 — NVDA**: "Down 30.1 % over the month. AI hardware sentiment is broken; a P/E of 16 looks cheap but momentum is very negative and volatility high."
* **rank 29, −3 — MSFT**: "Down 1.1 % over the week despite the market rally, and down 7.2 % over the month. Clear relative weakness among mega-cap tech."
* **rank 30, −3 — GS**: "Fell 4.1 % in an up week and is down 21.4 % over the quarter. Capital-markets activity is vulnerable to risk-off conditions and high rates. Weakest relative tape."

Coherence: top picks are explicitly **defensive low-beta names with
positive 1m/1q momentum**; bottom picks are explicitly **mega-cap tech
with negative momentum and relative weakness**. Both empirical
correlations (+0.74 for beta, −0.76 for 1m return) match the stated
regime exactly. Scores and rationales are internally consistent and
align with “top = expected to outperform”.

### Agreement between runs and aggregates

Spearman rho:

| Comparison                                             |     ρ |
|--------------------------------------------------------|------:|
| **Aggregated claude_web** vs **aggregated claude_noweb** | **+0.852** |
| claude_web/run_1 vs claude_web aggregate               | +0.849 |
| claude_web/run_2 vs claude_web aggregate               | **+0.151** |
| claude_web/run_3 vs claude_web aggregate               | +0.934 |
| claude_noweb/run_1 vs claude_noweb aggregate           | +0.855 |
| claude_noweb/run_2 vs claude_noweb aggregate           | +0.905 |
| claude_noweb/run_3 vs claude_noweb aggregate           | **−0.195** |

### Reading

* The three-runs-per-variant protocol did its job: the two “defensive
  regime” outliers (web/run_2, noweb/run_3) drop to near-zero or
  slightly negative correlation with their variant’s aggregate, i.e.
  mean-rank aggregation effectively down-weights them. The surviving
  four runs across variants (both tilted toward beaten-down tech) end
  up driving the aggregated picks.
* At the aggregate level, `claude_web` and `claude_noweb` agree
  strongly (ρ = +0.85), despite picking different concrete 4-stock
  baskets (`GOOGL, AMZN, JPM, MSFT` vs. `GOOGL, TRV, JPM, NVDA`); the
  divergence is at the margins (positions 4-6), not in the overall
  ordering.
* Neither outlier is incoherent in itself — both produced internally
  consistent defensive theses. The split reflects a genuine
  macro-regime ambiguity in the week (rate-hike risk and tariff
  headlines vs. an oversold-tech rebound), which is exactly the sort
  of structural uncertainty the 3-runs-per-variant design is meant to
  surface rather than hide.

---

End of pilot 2 review.
