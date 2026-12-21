# Architecture

Four small scheduled jobs, files in S3 and a static website. Nothing runs between jobs, and there is no database or API to keep alive. The [README](../README.md#architecture) has the overview diagram. This page covers how a day runs, how a number traces back to its source, and what happens when something breaks.

## Components

| Part | Code | Job |
|---|---|---|
| Refresh | `pipeline/refresh.py` | Every hour: archives each new official forecast, then updates the Now page's data |
| Collect | `pipeline/collect.py` | Every day: saves GFS, MOS, NOAA records and airport reports, catching up on missed days |
| Transform | `pipeline/parse.py`, `transform.py`, `job.py` | Every day: raw files to results, with checks before publishing |
| Health | `pipeline/health.py` | Every day: writes the Pipeline page's data, emails only when a person is needed |
| Cost breaker | `infra/guard.yaml` | Pauses jobs when usage or cost is abnormal |
| Website | `web/` | Static pages that read the published files. Explore runs its queries in the browser |
| Hosting | `infra/site.yaml` | S3 and CloudFront |

## A day

```mermaid
sequenceDiagram
    participant c as Collect
    participant r as S3 raw
    participant t as Transform
    participant m as S3 marts
    participant v as Visitor

    c->>r: 15:20 UTC. Save every source untouched
    t->>r: 15:40 UTC. Read the files still open to change
    t->>t: Merge, score, run the checks
    alt Every check passes
        t->>m: Write a new version folder
        t->>m: Point the manifest at it, last
    else A check fails
        t->>t: Publish nothing. Record why
    end
    v->>m: Read the manifest, then the files it names
```

The manifest is replaced last, so a visitor always gets one complete version. Older versions stay for a while, so a page that is already open keeps working.

## From a number back to its raw file

```mermaid
flowchart LR
    raw[("Raw file<br/>as downloaded")] --> cur["Curated row<br/>value + raw_key"]
    cur --> fact["Fact row<br/>forecast, actual, error,<br/>raw_key"]
    fact --> sums["Stored sums<br/>and counts"]
    sums --> chart(["Average on a chart"])
    fact --> explore(["Explore page"])
```

Every fact row carries `raw_key`, the file its forecast came from. `scripts/independent_check.py` follows that key back and recalculates the row without using any pipeline code.

## When something breaks

Each of these is simulated in the tests. None needs a person unless it lasts.

| What happens | What the system does | Tested in |
|---|---|---|
| The Weather Service is down | Keeps the last good forecast, shown with its real age | `test_refresh.py` |
| One city fails | The other four update | `test_refresh.py` |
| A format changes | The raw file is still saved. The rows are set aside and the rest is published | `test_refresh.py`, `test_transform.py` |
| A daily source is down for days | Catches up later, 60 days at a time | `test_collect_health.py` |
| The jobs miss whole days, or run three times | Same final answer as 30 clean days | `test_transform.py` |
| A data check fails | Publishes nothing. The last good version stays | `test_transform.py` |
| A job never runs | The health job notices and emails after 3 days | `test_collect_health.py` |
| A job runs in a loop | Refuses to repeat within 5 minutes, and an alarm pauses it | `test_collect_health.py`, and pausing one job was tested for real |
| Everything built from raw is lost | `scripts/recover.py` rebuilds it from the raw archive | `test_transform.py` checks that a rebuild equals the daily updates |

Not tested for real yet: the two larger cost responses, which pause every job or take the site offline.

## Limits worth knowing

- The transform has 512 MB of disk and 1,792 MB of memory. On December 21, 2026, a test run peaked at 1,084 MB in 68 seconds.
- Publishing the site uses GitHub Actions. Collecting and publishing data does not, so GitHub can be down without missing a forecast.
- Infrastructure and jobs are deployed by hand. The role GitHub uses can only replace website files and refresh CloudFront's copy.
