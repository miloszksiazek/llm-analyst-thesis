# GitHub Secrets used by this repository

Keep this list in sync with `.env.example` and the `env:` blocks in every
file under `.github/workflows/`. If you add or remove a secret, update
this table in the same PR.

Secrets are configured at Settings → Secrets and variables → Actions →
Repository secrets. The repository is private; secrets never appear in
logs because the code only reads them via `os.getenv` and no logger
emits their value.

| Secret name | Used by (workflow → step) | Purpose |
|-------------|---------------------------|---------|
| `ANTHROPIC_API_KEY` | `weekly_run.yml` → "Run weekly pipeline" | Claude Opus 5.5 API calls (both variants, every attempt). |
| `FRED_API_KEY` | `weekly_run.yml` → "Run weekly pipeline" | FRED macro series fetch. |
| `ALPACA_KEY_XGB` | `weekly_run.yml` (shared as the price-data fallback), `monday_orders.yml` → "Run broker rebalance" | Price data read-only fallback (weekly_run); live rebalance for the `xgb` paper account (monday_orders). |
| `ALPACA_SECRET_XGB` | same as above | Paired secret for `ALPACA_KEY_XGB`. |
| `ALPACA_KEY_CLAUDE_WEB` | `monday_orders.yml` → "Run broker rebalance" | Live rebalance for the `claude_web` paper account. |
| `ALPACA_SECRET_CLAUDE_WEB` | same as above | Paired secret for `ALPACA_KEY_CLAUDE_WEB`. |
| `ALPACA_KEY_CLAUDE_NOWEB` | `monday_orders.yml` → "Run broker rebalance" | Live rebalance for the `claude_noweb` paper account. |
| `ALPACA_SECRET_CLAUDE_NOWEB` | same as above | Paired secret for `ALPACA_KEY_CLAUDE_NOWEB`. |

## Not GitHub Secrets

The external scheduler (cron-job.org) authenticates to the GitHub REST
API with a fine-grained personal access token scoped to this repository
only; that token is stored in the scheduler's own secret manager, not
in GitHub Secrets. See `docs/external_scheduler.md` for the token setup.

## Workflows that read NO secrets

- `.github/workflows/watchdog.yml` — reads only committed files in the
  repository.
- `.github/workflows/missing_orders.yml` — same.

## Verifying completeness

```bash
grep -h "secrets\." .github/workflows/*.yml | \
  grep -oE "secrets\.[A-Z_0-9]+" | sort -u
```

Every name in that output must appear in the table above and in
`.env.example`.
