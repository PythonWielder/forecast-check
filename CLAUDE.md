# Forecast Check: notes for future sessions

Start with [PROGRESS.md](PROGRESS.md). The full plan is [WEATHER_DASHBOARD_SPEC.md](WEATHER_DASHBOARD_SPEC.md).

## Rules

- This repository is public. Never commit secrets, AWS account IDs or personal email addresses.
- Add no AWS service, scheduled job or alarm without asking the owner. The target is under $2 a month.
- Never invent data. A gap stays a gap, and one source never fills in for another.
- Never weaken a test or a data check to get past it.
- Raw files are never edited or deleted. Everything else can be rebuilt from them.
- Changes to the pipeline must keep `scripts/independent_check.py` separate: it may not import pipeline code.

## Commands

On Windows, use `.venv/Scripts/python`. There is no `make`.

    python -m pytest -q                              pipeline tests, about 2 minutes
    cfn-lint --ignore-checks W3002 -- infra/*.yaml
    cd web && npm run check && npm run build && npx playwright test
    python -m pipeline.transform rebuild data        needs the backfill first
    python scripts/independent_check.py data 1

AWS commands need `aws login --profile secure` first, then `AWS_PROFILE=secure`. More in [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Things that catch people out

- Pushing to `main` publishes the site. Jobs, data and infrastructure are deployed by hand.
- Publish data before a page that needs it.
- After a change that adds rows, run the transform once in AWS: it has 512 MB of disk.
- Evansville is on Central time. All windows use standard time, all year.
- A night belongs to the date it ends on.
- Averages come from stored sums and counts. Never average averages.
- The security policy is a meta tag in `web/src/pages.mjs`, because the CloudFront Free plan rejects custom headers.
- `web/vendor/` holds DuckDB's Parquet reader. Its version must match `@duckdb/duckdb-wasm`.

## Style

Plain words and short sentences, in the site and the docs. Say what is not known. No adjectives in place of evidence.
