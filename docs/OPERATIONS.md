# Operations

Everything runs in AWS by itself. GitHub is only for building and deploying.

| Job | When (UTC) | What it does |
|---|---|---|
| `forecast-check-refresh` | Every hour at :07 | Saves each new official forecast, refreshes the Now page |
| `forecast-check-collect` | 15:20 daily | Saves GFS, MOS, NOAA records and airport reports |
| `forecast-check-transform` | 15:40 daily | Merges what is new, checks it, publishes |
| `forecast-check-health` | 17:00 daily | Writes the Pipeline page data, sends the rare emails |
| `forecast-check-breaker` | On an alarm | Pauses jobs if usage or cost is abnormal |

```mermaid
stateDiagram-v2
    [*] --> Collecting
    Collecting --> Building: something arrived
    Collecting --> Partial: a source is down
    Partial --> Building: the rest carries on
    Building --> Published: checks pass
    Building --> Held: a check fails
    Held --> Building: next run
    Published --> [*]
```

Held means the last good results stay up. Lambda retries a crashed job twice, and the next day's run catches up on whatever was missed, 60 days at a time. The transform refuses to run within five minutes of its last recorded run, good or bad, so wait that long before running it again by hand.

A source that does not answer is skipped after about two minutes, and the download stops starting new requests after six, so a slow source cannot trip the cost breaker. If every daily source stops at once, check whether the breaker paused the download: its log group is `/aws/lambda/forecast-check-breaker`.

What it costs, and the worst case: [COST.md](COST.md).

## Emails

Only these are sent: a part broken for 3 days, its recovery, the first 7 good days in a row, a short summary each quarter, and the cost breaker.

## Commands

Sign in first: `aws login --profile secure`, then set `AWS_PROFILE=secure`.

| Task | Command |
|---|---|
| Rebuild everything from the raw archive, check and publish | `python scripts/recover.py` |
| Deploy the jobs | `python scripts/deploy_jobs.py` |
| Restart after the cost breaker | `python scripts/resume.py` |
| Publish the site | Push to `main`. By hand: `cd web && npm run build`, then `python scripts/publish.py site` |
| Run a job now | `aws lambda invoke --function-name forecast-check-transform out.json` |

**Add a city:** add it to `config/locations.yml` and to `CITIES` in `web/src/data.ts`, run `python scripts/backfill.py openmeteo ghcn mos asos`, publish `raw`, then recover and deploy the jobs and site.

## Still needs a person

- Keep the AWS payment card and the sharlay.com registration current.
- Paste the repair prompt from an email into Claude Code if a source changes for good.
- Move off the `python3.14` Lambda runtime before AWS retires it.
