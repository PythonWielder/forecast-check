# Progress

To resume: read `WEATHER_DASHBOARD_SPEC.md` and this file, then continue.

## Status: Milestone 0 in progress

Done
- Preflight, and owner approval of the spec's limits (2026-12-20)
- Public repo; certificate for weather.sharlay.com issued (us-east-1)
- Station metadata looked up from official sources (`config/locations.yml`)

- Cost protections deployed (`infra/guard.yaml`): breaker, usage alarms, budgets. Breaker logic is unit tested only
- Site stack deployed (`infra/site.yaml`) on the CloudFront Free plan (`scripts/attach_free_plan.py`), with a placeholder page
- Owner sent the `weather` CNAME target to add at GoDaddy

Next
1. Confirm the alert email subscription was clicked, and that weather.sharlay.com resolves.
2. Activate the `project` cost allocation tag once AWS lists it (up to 24 hours). Until then the project budget sees nothing.
3. Trigger every alarm and shutdown for real once the job functions exist.
4. Save real samples from each source, write `docs/SOURCES.md`, start CI.
5. Milestone 1, starting with the permanent forecast archive.

## Decisions
- NOAA daily records lagged 14 days at preflight. Show airport readings marked provisional until official values arrive; reprocess 45 days, not 14.
- The Free plan rejects custom response headers, so the Content Security Policy goes in a meta tag.
- Account Lambda concurrency is 10, probably too low to reserve per function. The account cap is the limit.
- `make` is not on the build PC; every make target needs a Python equivalent.

## Known quirks
- Open-Meteo Previous Runs (GFS), sampled days only: temperature present 2021 on; rain amount missing 2023-07, present 2024-07; rain probability missing 2024-07, present 2025-07. Find exact start dates during backfill.
- IEM MOS returned HTTP 429 for back-to-back requests. Space them out.
