# Progress

To resume: read `WEATHER_DASHBOARD_SPEC.md` and this file, then continue. The owner approved the spec's limits on 2026-12-20.

## Done
- Milestone 0: certificate, DNS, cost protections (`infra/guard.yaml`), hosting on the CloudFront Free plan (`infra/site.yaml`), alert email confirmed, CI
- Milestone 1: hourly forecast archive (`pipeline/refresh.py`), GFS and NOAA backfill (`scripts/backfill.py`), fact table (`pipeline/transform.py`), independent check, Now and Accuracy pages
- Owner requests (2026-12-20): hourly charts for today and tomorrow, Look back page comparing the same week across years (`web/src/history.ts`), full README. The spec's Look back page, past forecasts for a chosen day, is still to come and should join this one
- dan.sharlay.com and www.bodya.com moved to the CloudFront Free plan (templates in their own repos). `PriceClass` must be unset for a distribution to qualify

## Next
1. Activate the `project` cost allocation tag once AWS lists it (up to 24 hours after 2026-12-20). Until then the project budget sees nothing.
2. Milestone 2: daily collector and transform in Lambda (`forecast-check-collect`, `forecast-check-transform`), official forecasts in the fact table, MOS, hourly observations, email rules, Pipeline page. Until this exists, accuracy data only updates when run by hand.
3. Trigger pause-all, shutdown and the remaining alarms for real once those functions exist. Pausing one job was tested for real.
4. GitHub OIDC deploy role, so pushing publishes the site. It must reuse the OIDC provider owned by the `sharlay-sites` stack.
5. Milestones 3 to 6. The link on dan.sharlay.com is done.

## Commands
AWS commands need a browser sign-in that lasts up to 12 hours: `aws login --profile secure`, then set `AWS_PROFILE=secure`.

    python scripts/backfill.py ghcn snow openmeteo
    python -m pipeline.transform data/raw data/out
    python scripts/independent_check.py data/raw data/out
    python scripts/publish.py raw marts site
    python scripts/readme_charts.py data/out
    cd web && npm run build && node shots.mjs      README screenshots
    python scripts/deploy_jobs.py
    python scripts/resume.py        after the cost breaker trips

## Decisions
- NOAA records lag about 14 days: show airport readings marked provisional until official values arrive, and reprocess 45 days, not 14.
- The Free plan rejects custom response headers, so the Content Security Policy is a meta tag.
- Lambda concurrency is 10 for the whole account, probably too low to reserve per function. That cap is the limit.
- `make` is not on the build PC; every make target needs a Python equivalent.

## Known problems
- README numbers are written by hand from the charts. Recheck them whenever the charts are redrawn.
- The transform takes about a minute on the build PC, mostly the long-term normal join. Speed it up before moving it to Lambda.
- Old `marts/v1/<version>/` folders pile up. Add cleanup with the daily job.
- A missing page without a file extension redirects before showing the 404 page, like the other Sharlay sites.
