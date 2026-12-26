# Progress

To resume: read `WEATHER_DASHBOARD_SPEC.md` and this file, then continue. The owner approved the spec's limits on 2026-12-20.

## Done
- Milestone 0: certificate, DNS, cost protections (`infra/guard.yaml`), hosting on the CloudFront Free plan (`infra/site.yaml`), alert email confirmed, CI
- Milestone 1: hourly forecast archive (`pipeline/refresh.py`), GFS and NOAA backfill (`scripts/backfill.py`), fact table (`pipeline/transform.py`), independent check, Now and Accuracy pages
- Owner requests (2026-12-20): hourly charts for today and tomorrow, Look back page comparing the same week across years (`web/src/history.ts`), full README.
- dan.sharlay.com and www.bodya.com moved to the CloudFront Free plan (templates in their own repos). `PriceClass` must be unset for a distribution to qualify
- Milestone 2: daily collector (`pipeline/collect.py`), transform (`pipeline/transform.py`, `job.py`) and health job (`health.py`) in Lambda, MOS, airport readings, official forecasts ready to score, email rules, Pipeline page, `docs/OPERATIONS.md`, `docs/COST.md`. Gate results are below
- Publishing (2026-12-21): pushing to `main` publishes the site once the checks pass, through a role that can only write pages (`DeployRole` in `infra/site.yaml`). The repository variable `AWS_ROLE_ARN` holds its address. Jobs, results and infrastructure are still deployed by hand
- The `project` cost allocation tag is on since 2026-12-21, so the project budget only counts spending from about then
- Milestone 3 (2026-12-21): `agg_cube` in `pipeline/transform.py`, past forecasts for one day and the biggest misses on the Look back page (`web/src/day.ts`), and charts by city, month and rain chance on the Accuracy page (`web/src/more.ts`). The people-against-models chart is built and stays hidden until every day ahead has 100 matched cases
- Milestone 4 (2026-12-21): official forecasts since March 2021 from NOAA's archive (`scripts/ndfd.py`), run on the owner's PC at no AWS cost. People beat both models at every day ahead. The independent check covers them
- Milestone 5 (2026-12-21): Explore page (`web/src/explore.ts`, `presets.ts`). DuckDB-Wasm holds `explore.parquet` in the visitor's browser and answers both Perspective and the SQL box, so AWS only serves files. Every ready-made view is tested against the pipeline's own numbers
- Milestone 6 (2026-12-21): `CLAUDE.md`, `docs/ARCHITECTURE.md`, `DATA_MODEL.md`, `CUBE.md` and `docs/adr/`, new screenshots, README numbers recounted

## Next
1. Look at Explore on a real iPhone or Mac.
2. Compare the first real bill with `docs/COST.md`.

Decided 2026-12-21: the owner chose to skip the live test of pause-all, shutdown and the remaining alarms, because it takes the site offline. Pausing one job was tested for real. Do not run the rest without asking.

## Milestone 2 gate (2026-12-20)
Passed. On a temporary 20-minute schedule, the collector and the transform each succeeded on every scheduled run, at least five in a row, with every source and city. The daily schedules are back.
Simulated failures recover in `tests/test_transform.py` and `tests/test_collect_health.py`: source down, changed format, missed days and duplicate runs, over 30 bad days.
The test also showed memory growing with the number of saved forecasts. Files are now read one at a time, and the last run peaked at 1,214 of 1,792 MB.

## Commands
AWS commands need a browser sign-in that lasts up to 12 hours: `aws login --profile secure`, then set `AWS_PROFILE=secure`.

    python scripts/backfill.py openmeteo ghcn mos asos
    python -m pipeline.transform rebuild data
    python scripts/independent_check.py data 1        the number picks the random rows
    python scripts/publish.py raw marts site
    python scripts/readme_charts.py data
    cd web && npm run build && node shots.mjs      README screenshots
    python scripts/deploy_jobs.py
    python web/tests/fixtures/make_explore.py      after a rebuild, to refresh the Explore test data
    python scripts/resume.py        after the cost breaker trips

## Decisions
- NOAA records lag about 14 days: show airport readings marked provisional until official values arrive, and reprocess 45 days, not 14.
- The Free plan rejects custom response headers, so the Content Security Policy is a meta tag.
- Lambda concurrency is 10 for the whole account, probably too low to reserve per function. That cap is the limit.
- `make` is not on the build PC; every make target needs a Python equivalent.

- Costs (owner, 2026-12-21): add no AWS service, scheduled job or alarm without asking. Read spending with `aws budgets describe-budgets`, which is free; Cost Explorer calls cost $0.01 each.
- No monthly NDFD gap-fill job in AWS, for that reason. Missed days stay as gaps; `scripts/ndfd.py` can fill them from a PC. The seam check waits for 30 days in both copies.

- The transform has 512 MB of disk in Lambda, shared with its input files. After any change that adds rows, run it once in AWS straight away. On 2026-12-21 five more years of forecasts broke it until file names were stored once.

- Explore: Perspective reads from DuckDB through its virtual server, so its own 2.7 MB engine is never downloaded. Libraries are self-hosted, stored Brotli-compressed under `assets/packed/`, and total about 11 MB with the data. That page alone has a looser security policy (WebAssembly, `blob:` workers, inline styles), still with no `eval` and no other sites. DuckDB's Parquet reader is in `web/vendor/`.
- `@duckdb/duckdb-wasm` stays on 1.32.0, the newest stable version Perspective accepts.

## Outages
- 2026-12-24 to 2026-12-26: NOAA's daily records hung, the download ran out of time twice, and the cost breaker paused it, which stopped all five daily sources. Fixed in `pipeline/collect.py`: a silent source is skipped, runs are kept short, and progress is saved after each source.

## Known problems
- GitHub's machines have no WebGL in Firefox, so there too Explore correctly shows a table.
- Playwright's WebKit draws nothing for Explore's charts, on Windows and Linux, without an error. So the page checks the picture and shows the same view as a table when it is empty. Not seen on a real Safari yet.
- On Explore, colors follow the alphabetical order of what is shown. The ready-made views match the other pages; a view that leaves out a source may not.
- README numbers are written by hand from the charts. Recheck them whenever the charts are redrawn.
- The airport data has 22 values dropped because they disagree with NOAA's record. They are real gaps, not errors to fix.
- A missing page without a file extension redirects before showing the 404 page, like the other Sharlay sites.
