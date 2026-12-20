# Indiana Forecast Check: Build Spec

**Handoff document for Claude Code.** Read all of it before writing code, then start with [How to work](#1-how-to-work).

**Site:** `weather.sharlay.com`, linked from `dan.sharlay.com`
**Owner:** Dan Sharlay

**The question the site answers:** How accurate are weather forecasts in Indiana, where are they least reliable, and do the human forecasters beat the models?

The site does three things:

1. **Now:** shows the current official forecast for five cities, with each day's forecast next to its track record
2. **Then:** lets visitors pick any past day and see what was forecast 7 to 1 days ahead, and what happened
3. **Overall:** measures accuracy across sources and years, with pivots

The track record is what sets it apart from an ordinary weather page.

`api.weather.gov` serves only the current forecast and recent observations. History must come from the archives in [section 4](#4-data-sources).

---

## 1. How to work

**This is a fire-and-forget project.** Build it in one continuous effort, then it must run for years without the owner watching. Design every choice around one question: what happens if nobody looks at this for a year?

### Ask once, at the start

Run a preflight, then ask for everything missing in **one message**:

- Path to the existing Sharlay site repo, and the AWS profile to use
- GitHub access and the new repo name
- Alert email address (stored outside the repo)
- Confirmation of the limits below

### Then work without stopping

The owner pre-approves the following, within these limits:

| Allowed | Limit |
|---|---|
| New AWS resources named in this spec, tagged `project=forecast-check` | Expected running cost under $2 a month |
| One-time backfill cost | $5 in total |
| Creating and pushing to the new public repo | That repo only |
| DNS record and certificate for `weather.sharlay.com` | That name only |
| Adding one link on `dan.sharlay.com` | One link, no other changes |

**Stop and ask only if** a step would exceed a limit, change or delete anything that already exists (apart from that link), expose a secret, or need a login only the owner can do. Put any such questions in one message and keep working on everything else.

### Ground rules

1. **Inspect the existing site repo first** and reuse its conventions for infrastructure, deployment, DNS and style.
2. **Milestones are checkpoints, not approval stops.** When the automated gate passes, commit, deploy and continue. When it fails, fix it. Never weaken a test to pass a gate.
3. **Keep `PROGRESS.md` current:** finished work, next step, decisions and known problems. If a session ends or hits a usage limit, a new one must be able to resume from the word "continue."
4. **Verify external facts.** Check items marked **VERIFY** against a live response or current docs, and record the result in `docs/SOURCES.md`. If the spec is wrong, adapt, write an ADR and continue.
5. **Ship without optional parts if needed.** If NDFD, MOS or the explorer cannot meet its limits after a serious attempt, hide it, document why, and finish the rest.
6. **Never invent data.** Missing data shows as missing. Demo data never reaches production.
7. **Never put these in the public repo:** secrets, AWS account IDs, or personal email addresses.

For anything not covered, choose the option that needs the least upkeep and record it in a short ADR.

## 2. Scope

**In scope**

- Five Indiana cities, with Fort Wayne as the headline
- Current official 7-day forecast, refreshed hourly
- Day-by-day history of past forecasts and outcomes
- Multi-year backfill plus a live daily collector
- Forecasts 1 to 7 days ahead
- High temperature, low temperature, chance of precipitation, and precipitation yes/no
- Fixed charts, a pivot explorer, and a pipeline status page
- Excellent GitHub documentation

**Out of scope**

- Always-on servers or databases
- User accounts, or any stored visitor data
- Making our own forecasts
- Severe weather alerts. Link prominently to weather.gov for warnings and safety information.

## 3. Locations

Keep these in `config/locations.yml`. Adding a city must need no code changes.

| City | Station | Why | IANA time zone | Standard offset |
|---|---|---|---|---|
| Fort Wayne | KFWA | Headline city | America/Indiana/Indianapolis | UTC-5 |
| South Bend | KSBN | Lake-effect snow | America/Indiana/Indianapolis | UTC-5 |
| Indianapolis | KIND | Largest audience | America/Indiana/Indianapolis | UTC-5 |
| Lafayette | KLAF | Western Indiana | America/Indiana/Indianapolis | UTC-5 |
| Evansville | KEVV | Far south, milder | **America/Chicago** | **UTC-6** |

- **Evansville is on Central time.** Test this explicitly.
- Look up coordinates, elevation and NOAA climate station IDs from official station metadata. Do not type them from memory.
- **VERIFY** that KLAF has a sufficiently complete daily climate record. If not, report the gap and propose an alternative.
- Request forecasts for the airport's coordinates, not the city center. Otherwise distance gets measured as forecast error.

## 4. Data sources

### Observations: what happened

| Source | Use | Notes |
|---|---|---|
| NOAA daily climate records (GHCN-Daily, via NCEI) | Official daily high, low and precipitation | Primary truth for daily values |
| Iowa Environmental Mesonet (IEM) ASOS archive | Hourly readings, 12-hour precipitation | Light quality control; validate it |

### Forecasts: what was predicted

| `source_key` | Source | Kind | History | Milestone |
|---|---|---|---|---|
| `openmeteo_gfs` | Open-Meteo Previous Runs API, GFS | Raw model | Mar 2021 on; most other models Jan 2024 on | 1 |
| `nws_mos` | IEM MOS archive (GFS and GFS Extended) | Statistically corrected model | GFS Dec 2003 on; Extended Jul 2020 on | 2 |
| `nws_official` | `api.weather.gov`, collected daily | Official, human-edited | From launch day | 2 |
| `nws_official` | NDFD archive, `s3://noaa-ndfd-pds/` | Official, human-edited | Apr 2020 on | 4 |
| `persistence` | Computed | Baseline: the latest observed day repeats | Full | 1 |
| `climatology` | Computed | Baseline: the long-term normal | Full | 1 |

Rules:

- **Label sources honestly.** Model output is never called "the National Weather Service forecast."
- **Collected and archived official forecasts** share `nws_official`, and `ingest_method` tells them apart. See [One continuous official history](#one-continuous-official-history).
- **Baselines must not see the future.** Persistence uses only days complete at issue time. Climatology uses only earlier years.
- `api.weather.gov` needs no key but expects an identifying `User-Agent`. Supply it through configuration.
- **VERIFY** Open-Meteo's free-tier limits and terms. Its data is CC BY 4.0, so credit it visibly on the site.
- **VERIFY** whether Previous Runs provides precipitation probability. If not, rain-chance history comes from MOS and later NDFD. Do not fabricate probabilities from rain amounts.

### Permanent forecast archive

`api.weather.gov` does not serve past forecasts, so **from launch day we keep our own permanent archive.** The backfill covers the past; this covers everything after it.

- **Save three products per city, untouched:** the 12-hour period forecast, the hourly forecast, and the detailed gridpoint data. **VERIFY** the current endpoints and fields.
- **Keep every field,** including ones the site does not use yet: wind, gusts, humidity, dew point, sky cover, snow and ice amounts, and forecast text. They cannot be fetched again later.
- **Save every new issuance,** not just the daily one. The hourly job compares the forecast's own update time and content hash with the last saved copy, and archives it only if it changed.
- **Mark the standard daily issue** with `is_standard_issue`. Only that one feeds accuracy results; the others support later analysis of how forecasts change during the day.
- **Record for each file:** city, product, issue time, fetch time, source URL and content hash.
- **Keep it forever.** No expiry rule on `raw/`. Turn on S3 versioning for the raw archive only, and block deletion by the pipeline's own IAM role. Moving old files to cheaper storage is fine if reprocessing still works.
- **Publish a detailed Parquet version** in `curated/forecast_detail/`, one row per city, issue time, valid time and variable, so the history can be queried without parsing JSON.
- **Measure storage after the first week** and project the yearly size and cost in `docs/COST.md`.

### One continuous official history

There is no switchover date. The official history is one series, and each row is filled from the best copy available:

1. **Our own archive** of `api.weather.gov` (`ingest_method = live`)
2. **NDFD archive** (`ingest_method = ndfd`), only where we have no live copy: dates before launch, and any days the collector missed
3. **Otherwise missing.** Never fill an official gap with GFS, MOS or any other source.

Rules:

- Choose per city, variable, target date, period and lead. The fact table keeps one winning row; `curated/` keeps both copies.
- The choice is made by the transform, so charts, pivots and the cube need no special handling. Rebuilding from `raw/` must give the same result.
- Use the same standard issue time and time windows for both copies.
- **Check the seam.** Compare automatically once at least 30 days exist in both. If they differ materially, mark the join date on affected charts and say so in the next health email. Do not hide it.
- A monthly job fills missed days from NDFD. It is separate from the daily pipeline because it needs GRIB2 tools, and its failure affects nothing else. If it cannot run within the cost limit, leave the gaps visible.
- `openmeteo_gfs` and `nws_mos` are **comparison sources, not stand-ins.** They keep updating daily after launch.
- NOAA and IEM observations also continue permanently. Forecasts alone cannot show what happened.

## 5. Comparison rules

This is where a project like this usually goes wrong. Put the final rules in `docs/METHODOLOGY.md`.

1. **Match the time window.**
   - NOAA climate days run midnight to midnight in **local standard time**, all year. They do not shift for daylight saving.
   - Official NWS highs and lows cover daytime and overnight windows, not calendar days. **VERIFY** the exact hours.
   - Build the observed value over the same window as the forecast, using hourly data where needed. Hourly readings can miss the true peak; measure and document that bias against the daily record.
2. **Define lead time once.** `lead_days` = target local date minus issue local date. Use one standard issue time per day for official and MOS forecasts.
3. **Handle Open-Meteo's lead time separately.** It supplies values at fixed day offsets, not one issued forecast. Record this in `lead_method` and explain the difference.
4. **Compare like with like.** Head-to-head charts use only rows where every compared source has the same city, date, period, variable and lead. Show the matched sample size.
5. **Precipitation event** means at least 0.01 inch in the window. Trace amounts do not count.
6. **Never average across variables.** Degrees and probabilities do not mix.
7. **Show sample sizes everywhere.** Suppress or visibly flag groups with fewer than 30 observations.

### Metrics

| Metric | Formula from stored sums | Meaning |
|---|---|---|
| Bias | `sum_error / n` | Positive means forecast too warm |
| MAE | `sum_abs_error / n` | Typical miss |
| RMSE | `sqrt(sum_sq_error / n)` | Punishes big misses |
| Brier score | `sum_sq_error / n` for probabilities | Accuracy of rain chances |
| Skill | `1 - MAE / MAE_baseline` on matched rows | Improvement over a naive guess |

`error = forecast - observed`.

## 6. Architecture

```mermaid
flowchart LR
    subgraph SRC["Public sources"]
        OM["Open-Meteo<br/>Previous Runs"]
        MOS["IEM<br/>MOS and ASOS"]
        NWS["api.weather.gov"]
        NCEI["NOAA daily<br/>climate records"]
        NDFD["NDFD archive"]
    end

    subgraph AWS["AWS"]
        EB["EventBridge<br/>Scheduler"]
        COL["Lambda<br/>collect daily"]
        LIVE["Lambda<br/>refresh hourly"]
        NOW[("S3 live<br/>current forecast")]
        TRN["Lambda<br/>transform and check"]
        RAW[("S3 raw<br/>immutable")]
        CUR[("S3 curated<br/>Parquet")]
        MART[("S3 marts<br/>facts and cube")]
        CF["CloudFront"]
        SNS["Failure alert"]
    end

    subgraph BR["Visitor's browser"]
        CURR["Forecast now"]
        HIST["Look back"]
        FIX["Accuracy charts"]
        PIV["Pivot explorer<br/>Perspective and DuckDB-Wasm"]
    end

    BF["One-time backfill<br/>run manually"]

    EB --> COL
    EB --> LIVE
    NWS --> LIVE
    LIVE --> NOW
    LIVE --> RAW
    NOW --> CF
    NWS --> COL
    OM --> COL
    MOS --> COL
    NCEI --> COL
    COL --> RAW
    OM --> BF
    MOS --> BF
    NCEI --> BF
    NDFD --> BF
    BF --> RAW
    RAW --> TRN
    TRN --> CUR
    CUR --> MART
    TRN -.-> SNS
    MART --> CF
    CF --> CURR
    CF --> HIST
    CF --> FIX
    CF --> PIV
```

### Stack

| Layer | Choice | Reason |
|---|---|---|
| Pipeline | Python, DuckDB for transforms | SQL is readable, and DuckDB writes Parquet |
| Schedule | EventBridge Scheduler and Lambda | No idle cost |
| Storage | S3: JSON or CSV raw, Parquet curated | Cheap and reprocessable |
| Front end | Static TypeScript site | Same hosting model as the existing sites |
| Pivot | Perspective | Open-source pivot grid and charts |
| Browser SQL | DuckDB-Wasm | Real SQL without a server |
| Infrastructure | Match the existing repo; otherwise AWS SAM | One command to deploy |
| CI/CD | GitHub Actions with AWS OIDC | No stored AWS keys |

Check that the Lambda package fits its size limit. NDFD decoding needs GRIB2 tools, so keep it out of the daily Lambda.

### S3 layout

```text
raw/source=<source>/product=<product>/ingest_date=YYYY-MM-DD/<city>_<run_id>.json.gz
curated/forecast/source=<source>/year=YYYY/*.parquet
curated/forecast_detail/source=<source>/year=YYYY/*.parquet
curated/observation/year=YYYY/*.parquet
marts/v1/fact_verification.parquet
marts/v1/agg_cube.parquet
marts/v1/dim_*.parquet
marts/v1/history/city=<city>/YYYY-MM.json
marts/v1/manifest.json
live/current.json
```

- `raw/` and `curated/` stay private. CloudFront exposes only the site, `marts/` and `live/`.
- Raw files are never edited. Every curated row can be traced to one through `raw_key`.
- `live/current.json` is written by a small hourly job. It is for display only. Accuracy uses the once-a-day standard issue, so extra refreshes never enter the fact table. The job also archives each new issuance under `raw/` before updating the live file.
- Visitors never call `api.weather.gov` directly. This controls load and keeps the site working during an API outage.
- History files are small monthly JSON files, so looking up one day does not require DuckDB.
- Publish marts atomically: write versioned files, validate them, then update `manifest.json` last.

## 7. Data model

A star schema. The verification fact is precomputed because it feeds everything visitors see.

```mermaid
erDiagram
    DIM_CITY ||--o{ FACT_VERIFICATION : "located in"
    DIM_DATE ||--o{ FACT_VERIFICATION : "valid on"
    DIM_SOURCE ||--o{ FACT_VERIFICATION : "issued by"
    DIM_VARIABLE ||--o{ FACT_VERIFICATION : "measures"
    DIM_LEAD ||--o{ FACT_VERIFICATION : "ahead by"

    DIM_CITY {
        string city_key PK
        string city_name
        string station_id
        string time_zone
        string region
    }
    DIM_DATE {
        date date_key PK
        int year
        int month
        string season
    }
    DIM_SOURCE {
        string source_key PK
        string source_name
        string kind
        string attribution
    }
    DIM_VARIABLE {
        string variable_key PK
        string unit
        string metric_family
    }
    DIM_LEAD {
        int lead_days PK
        string lead_band
    }
    FACT_VERIFICATION {
        string source_key FK
        string city_key FK
        string variable_key FK
        date target_date FK
        int lead_days FK
        string period
        timestamp issued_at_utc
        string lead_method
        string ingest_method
        double forecast_value
        double observed_value
        double error
        double abs_error
        double sq_error
        string raw_key
    }
```

**Grain:** one row per source, city, variable, target date, period and lead day. `period` is `daily`, `day` or `night`. Enforce uniqueness with a test.

Store probabilities as 0 to 1 and precipitation outcomes as 0 or 1. Store temperatures in °F.

## 8. The semi-cube

There is no cube server. Precomputed rollups in Parquet give cube behavior:

```sql
COPY (
    SELECT
        f.source_key,
        f.variable_key,
        f.period,
        f.city_key,
        f.lead_days,
        d.month,
        d.year,
        GROUPING(f.city_key, f.lead_days, d.month, d.year) AS grouping_id,
        COUNT(*)         AS n,
        SUM(f.error)     AS sum_error,
        SUM(f.abs_error) AS sum_abs_error,
        SUM(f.sq_error)  AS sum_sq_error
    FROM fact_verification AS f
    JOIN dim_date AS d ON d.date_key = f.target_date
    GROUP BY
        f.source_key, f.variable_key, f.period,
        CUBE (f.city_key, f.lead_days, d.month, d.year)
) TO 'agg_cube.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
```

- **Source, variable and period are always grouped,** never rolled up. Their totals would be meaningless.
- **Store only additive measures:** counts and sums. Calculate averages at query time. Averaging averages gives wrong answers.
- **Use `grouping_id`** to tell a subtotal from a genuinely missing value. A query must select exactly one grouping level, or it will double count.
- **Season rolls up from month.** Do not add it as a separate cube dimension.
- **Matched comparisons and skill** depend on which sources are selected. Compute them from fact rows, not the cube.

**Who uses what**

- Fixed charts read the small cube.
- Perspective reads **fact rows**, where averaging `abs_error` is correct. Never feed it cube rows, because it would add subtotals together.
- RMSE needs a square root after aggregation. Calculate it in DuckDB, or show mean squared error clearly labeled.

**Required test:** for every grouping level, cube results must equal the same query run on the fact table.

## 9. Website

### Page 1: Now (home page)

- Current official 7-day forecast, opening on Fort Wayne with a simple city switcher: highs, lows, rain chance and a short description
- **A track record beside each day,** such as "High 41°, usually within 3° this far ahead" (illustrative numbers)
- Track records come only from `nws_official` rows for the same city, variable and lead. Never attach a model's error to the official forecast. With fewer than 30 cases, show "still collecting."
- Latest airport observation, with its time
- "Issued at" and "updated at" times. If data is over 3 hours old, show a clear stale notice instead of hiding it.
- A one-line accuracy headline linking to Page 3, and a link to weather.gov for warnings

### Page 2: Look back

- Pick a city and any past date. Open on yesterday, with previous and next buttons and a shareable URL.
- Show what each source forecast for that day at 7, 6, 5, 4, 3, 2 and 1 days ahead, then what actually happened
- Chart how the forecast converged on, or missed, the outcome
- "Biggest misses" list: the largest errors by city and source, each linking to its day. Check these against raw data first, because extreme errors are often data faults.
- Show which dates each source covers. Missing leads stay blank.
- Organize by **target date**, not issue date, so Open-Meteo's fixed offsets and issued forecasts can appear together honestly

### Page 3: Accuracy

Pages 1 to 3 must be fast and readable on a phone. Load DuckDB and Perspective only on Page 4.

1. A one-sentence headline generated from current data, such as the typical Fort Wayne miss three days ahead
2. Error by days ahead, one line per source, with baselines
3. City comparison: where forecasts are least reliable
4. Warm or cold bias by month
5. Rain-chance reliability: when they said 30%, how often did it rain?
6. Human versus model, on matched rows only. Hide this until there is enough data.

Every chart needs a plain-language takeaway, a sample size, a date range and a source. Generate takeaways from data so they cannot go stale.

### Page 4: Explore

- Loads its heavy libraries only when opened, with a progress indicator
- Perspective grid and charts with drag-and-drop rows, columns, filters and measures
- Four or five preset views, so it never opens blank
- SQL box using DuckDB-Wasm, with example queries including a `GROUP BY CUBE`
- CSV export, and a shareable view stored in the URL
- On a phone, show the presets and suggest a larger screen for free pivoting

### Page 5: Pipeline

- Last successful run, data freshness, and rows by source
- A calendar of good, partial and missed days
- Latest data-check results
- Links to the source code, methodology and data files

### Design and quality

- Match the Sharlay sites, with a restrained style
- Color-blind-safe palette, with each source always the same color
- Keyboard usable, with text alternatives for charts
- Pages 1 to 3 targets: Lighthouse 95+ for performance and accessibility on mobile
- Self-host libraries. No tracking.
- Footer credits every source and says the site is not affiliated with or endorsed by NOAA or the NWS

## 10. Operations

### Hourly refresh

Fetch the current forecast and latest observation for each city, archive any new issuance to `raw/`, validate the data, then replace `live/current.json`. On failure, keep the last good data with its original timestamp. It runs separately from the daily pipeline, so neither can break the other.

### Daily run

```mermaid
sequenceDiagram
    autonumber
    participant E as Scheduler
    participant C as Collector
    participant P as Public APIs
    participant R as S3 raw
    participant T as Transform
    participant M as S3 marts
    participant A as Alert

    E->>C: Start daily run
    loop Each city and source
        C->>P: Request data
        alt Success
            P-->>C: Response
            C->>R: Save untouched response
        else Failure after retries
            C->>R: Record the gap
        end
    end
    C->>T: Start transform
    T->>R: Read new and late data
    T->>T: Build, then run checks
    alt Checks pass
        T->>M: Publish files, then manifest
    else Checks fail
        T->>A: Alert and keep last good data
    end
```

### Reliability

- Runs are idempotent: repeating a day gives the same result with no duplicates
- One source failing does not stop the others
- Retry with backoff and respect rate limits
- Reprocess the last 14 days daily, because NOAA records arrive late and get corrected
- Detect a missing run as well as a failed one. Email only under the rules below.

### Running unattended

| What goes wrong | What happens without the owner |
|---|---|
| A run fails | Retries, then the next run catches up on all missed dates it can still fetch |
| One source is down | Others continue; its charts show the last good date |
| A source changes its format | Raw data is still saved, bad rows are quarantined, last good results stay up |
| A source is gone for 14 days | Marked "ended" and removed from current comparisons; its history stays |
| The official collector misses days | A monthly job fills gaps from NDFD where possible |
| A data check fails | Nothing new is published; the site keeps the last good version |
| The whole pipeline stops | Pages show the data's age, calculated in the browser, so the site cannot pretend to be current |
| Costs rise | See the cost breaker below |

Design rules:

- **All schedules run in AWS, never in GitHub Actions.** GitHub turns off scheduled workflows in public repos after a period without activity. Actions is for build and deploy only.
- **Production needs nothing from GitHub.** The site and pipeline keep running even if CI breaks.
- **No expiring credentials.** Use IAM roles and OIDC, and a DNS-validated certificate that renews itself.
- **No automatic dependency updates in production.** Pin and bundle everything, with no CDN scripts. A working build should stay unchanged.
- **Use the newest Lambda runtime with the longest support,** and record its end-of-support date in `docs/OPERATIONS.md`.
- **Features turn themselves on.** Track records, the human-versus-model chart and similar items appear when they have enough data, with no deployment.
- **The seam check runs itself.** After 30 overlapping days it records the result, and marks the join on charts if the difference is material.
- **Recovery is one command,** safe to repeat: `make recover` rebuilds everything from `raw/`.

**Email rules.** Alerts must be rare enough to be read:

- One email when something has been broken for 3 days, and one when it recovers
- One when the cost alert or breaker triggers
- One when the first 7 unattended days succeed
- One short health summary each quarter, which also proves that email still works

Each email says what broke, whether data is being lost, and the exact prompt to paste into Claude Code to fix it.

**Cost breaker.** See [Cost protection](#cost-protection).

**What still needs a person:** keeping the AWS payment card and domain registration current, confirming the alert email subscription once, and running a repair prompt if a source changes for good. List these in `docs/OPERATIONS.md`.

### Data checks

- Unique fact grain, with valid foreign keys
- Temperatures within -40 to 120 °F, highs not below lows over the same window
- Probabilities from 0 to 1
- Expected city, lead and variable coverage for each source
- Unusual row-count changes
- `issued_at_utc` is before the target window starts (where an issue time exists)

### Cost protection

AWS has no true spending cap, and billing data arrives hours late. So the main protection is **a design that cannot spend much**. Alerts and shutdowns are the backup. Build and test all of this before anything else.

**Layer 1: limits built into the design**

- **Website traffic:** put the distribution on CloudFront's Free flat-rate plan, which has no overage charges. **VERIFY** that this account qualifies, that a plan slot is free, and that it supports what the site needs, such as response headers. If it cannot be used, **do not launch on pay-as-you-go without asking the owner.**
- **No way around CloudFront:** S3 is private, with no public bucket, Lambda URL or API endpoint.
- **Lambda:** one copy of each function at a time, short timeouts and modest memory. If the account's concurrency quota prevents reserving this, document the cap that applies instead.
- **No loops:** no function is triggered by files that it, or a function it starts, writes. Limit retries to 2 and cap catch-up work per run.
- **Storage:** version only the raw archive. Files rewritten hourly or daily must not pile up old versions: expire those after 7 days. Clean up failed uploads.
- **Logs:** 30-day retention, and never log full responses.
- **Banned without approval:** EC2, NAT gateways, RDS, Redshift, OpenSearch, Glue, SageMaker, provisioned concurrency, customer-managed KMS keys, and anything billed while idle. Enforce this with the IAM permissions on the deploy role.

**Layer 2: fast watchdog, based on usage**

Usage metrics arrive in minutes, long before billing data. Alarm on abnormal Lambda runs, run time and S3 activity, at about 5 times normal. An alarm pauses the affected job automatically.

**Layer 3: slower watchdog, based on cost**

| Trigger | Action |
|---|---|
| This project reaches $5 in a month, or is forecast to reach $10 | Email |
| This project reaches $10 | Pause all jobs except the small raw archive; the site stays up |
| **Whole AWS account** reaches $20 above its normal baseline | Pause everything in this project, take its site offline, and email urgently |

- Measure the account's baseline during preflight, because the other sites share the bill.
- The breaker may act only on this project. It never touches the other sites.
- Forecast archiving resumes as soon as the owner restarts it. Gaps are filled from NDFD where possible.
- Restarting always takes a person: `make resume`.

**Layer 4: account safety**

The largest surprise bills usually come from stolen keys, not from a small project. During preflight, check and report, but do not change:

- MFA on the root user, and no root access keys
- No long-lived access keys that are unused or exposed
- No secrets in the Sharlay repos or their history
- No forgotten resources running in any region

**Prove it.** Trigger every alarm and shutdown with test events before launch. In `docs/COST.md`, calculate the worst month if every job ran nonstop at its limit, both with and without the breaker. If the figure without the breaker is over $100, tighten the limits.

### Security


- **Target: under $2 a month.** Estimate it before deployment and compare it with the real bill in `docs/COST.md`.
- **Create the cost protections before any other resource.**
- S3 is private, with CloudFront origin access control
- Least-privilege IAM; GitHub OIDC limited to this repository and its deployment branch
- Content Security Policy that permits WebAssembly without allowing general `unsafe-eval`
- Pin dependencies. Security alerts may be on, but nothing updates or deploys itself.

## 11. Milestones

Run these back to back without waiting for approval. Each leaves a working, deployed site, so stopping at any point is safe. Every "Gate" is an automated check.

### Milestone 0: Verify and set up
- Inspect the existing site repo. Resolve **VERIFY** items with small sample requests.
- Create the repo, CI, all cost protections and skeleton docs.
- **Gate:** `docs/SOURCES.md` has a real sample from each source, and CI passes.

### Milestone 1: Current forecast and one honest chart
- Backfill Open-Meteo and NOAA daily records for five cities. Add the baselines, fact table and tests.
- Start the permanent forecast archive first. Every day without it is detail that may be lost.
- Publish the Now page with the hourly refresh, showing "still collecting" for track records.
- Publish error by days ahead.
- **Gate:** the current forecast and live chart work, and the independent check passes.
- **Independent check:** a separate script, sharing no transform code, recomputes 200 random fact rows straight from raw files and must match every one. It also checks plausibility: error generally grows with days ahead, and one-day forecasts beat climatology. Investigate any surprise before continuing.

### Milestone 2: Live pipeline and more sources
- Add the daily collector, official NWS forecasts, MOS and hourly observations.
- Add alerts and the Pipeline page.
- **Gate:** three consecutive scheduled test runs succeed, and simulated failures (source down, changed format, missed days, duplicate run) all recover without help.
- Build `forecast_detail` from the archive started in Milestone 1.
- Do not wait for real days to pass. The live system counts its first 7 unattended days and emails the result.

### Milestone 3: Cube and full story
- Build the cube, Look back page, remaining fixed charts and mobile polish.
- **Gate:** cube tests pass at every grouping level and performance targets are met.

### Milestone 4: NDFD archive
- **Start with a probe:** process one month for one variable. Project the full size, runtime and cost. Continue if the total one-time cost stays within $5. Otherwise reduce the scope to one daily issue, then to fewer years. If it still does not fit, skip it and document why.
- Extract five grid points from each file, in `us-east-1`, using resumable batches.
- Apply the source priority rule, and install the monthly gap fill and automatic seam check.
- Backfill the track records on Page 1 and official history on Page 2.
- **Gate:** the human-versus-model chart covers several years on matched rows.

### Milestone 5: Explorer
- Add Perspective, DuckDB-Wasm, presets, SQL, export and shareable links.
- **Gate:** preset results match pipeline results, and Pages 1 to 3 are no slower.

### Milestone 6: Documentation finish
- Write docs during every milestone. This milestone is for polish, screenshots, and a fresh-clone test that follows the README exactly.
- **Handover:** send one final summary with the live link, the repo link, anything skipped and why, the projected cost, and the short list of things that still need a person.

## 12. GitHub documentation

The goal is shock and awe through clarity: a hiring manager gets it in 30 seconds, and an engineer finds real depth in 10 minutes. Impress with evidence, not adjectives.

### README order

1. Name, one-line question and live link
2. Screenshot or short GIF of the real site
3. **What the data shows:** three real findings with numbers and dates
4. Badges that mean something: CI status, last data update, license
5. Architecture diagram
6. Engineering highlights, each linked to its code
7. Quick start that works from a fresh clone, using a small sample dataset and no AWS account
8. Links to deeper docs
9. Limitations, data credits and license

### Docs

| File | Contents |
|---|---|
| `docs/ARCHITECTURE.md` | Components, data flow, failure behavior |
| `docs/DATA_MODEL.md` | Star schema, grain, data dictionary |
| `docs/CUBE.md` | How the semi-cube works and why there is no cube server |
| `docs/METHODOLOGY.md` | Time windows, lead time, metrics, known biases |
| `docs/SOURCES.md` | Endpoints, samples, limits, licenses, quirks |
| `docs/OPERATIONS.md` | Runbook: rerun, backfill, recover, add a city |
| `docs/COST.md` | Estimate compared with the real bill |
| `docs/adr/` | Short decision records |
| `CLAUDE.md` | Commands, conventions and rules for future sessions |

### Mermaid diagrams

| Diagram | Type | Location |
|---|---|---|
| System architecture | `flowchart` | README |
| Star schema | `erDiagram` | DATA_MODEL |
| Daily run | `sequenceDiagram` | ARCHITECTURE |
| Run states: running, published, partial, failed | `stateDiagram-v2` | OPERATIONS |
| Row lineage from raw file to chart | `flowchart` | ARCHITECTURE |
| Cube grouping levels | `flowchart` | CUBE |
| Matching forecast and observation windows | `gantt` or `flowchart` | METHODOLOGY |

- Start from the diagrams in this spec, and update them to match what was built.
- Validate Mermaid in CI. Check rendering on GitHub in light and dark mode.
- One idea per diagram, about 15 nodes at most, except the main architecture diagram.

### First ADRs

1. Parquet and DuckDB instead of a cube server
2. Pivoting in the browser instead of through an API
3. Immutable raw storage
4. Local standard time windows
5. Keeping model, MOS and official forecasts separate

### Writing rules

- No invented metrics, unearned badges or words like "blazing fast" and "enterprise-grade"
- Every performance, cost or accuracy number must be reproducible
- State plainly that the project was built with Claude Code, and describe how the output was verified

## 13. Testing

- **Unit:** parsing, time windows, lead days, metrics
- **Time cases:** both daylight saving changes, Evansville on Central time, New Year, February 29
- **Contract:** saved sample responses from every source, so format changes fail clearly
- **Data:** every check in section 10
- **Source priority:** live beats NDFD, NDFD fills a gap, and no other source ever does
- **Cube:** rollups equal fact-table results
- **End to end:** sample raw data through to a rendered chart
- **Live:** stale data, partial city failure and an API outage
- **Browser:** Pages 1 to 3 and one Explore preset, at desktop and phone sizes

CI must not depend on live weather APIs.

- **Unattended:** simulate 30 days of runs, including outages, late data and a format change. The final data must match a clean run wherever the source data was recoverable.

## 14. Final acceptance

- [ ] Five cities, 1 to 7 days ahead, with multi-year history
- [ ] Current 7-day forecast refreshed hourly, with track records
- [ ] Every new official forecast since launch is archived in full, with no expiry
- [ ] Any covered past date shows what was forecast and what happened
- [ ] Daily updates with visible pipeline health
- [ ] Pivot explorer and SQL box work in current Chrome, Safari, Firefox and Edge
- [ ] Cube matches the fact table at every grouping level
- [ ] Every published number traces back to a raw file
- [ ] A fresh clone runs locally in under 10 minutes
- [ ] Every diagram renders on GitHub
- [ ] Actual cost is under $2 a month, or the difference is explained
- [ ] Linked from `dan.sharlay.com`
- [ ] Every failure in "Running unattended" has been simulated, and the result recorded
- [ ] Nothing in production depends on GitHub, a laptop or an expiring credential
- [ ] The archive, alerts, usage watchdog and cost breaker are tested and on
- [ ] The calculated worst month is documented and under $100 even if the breaker fails

---

## Kickoff prompt

Paste this into Claude Code with this file in the repo root:

> Read WEATHER_DASHBOARD_SPEC.md completely. Run the preflight and ask me for everything you need in one message. After I answer, build the whole project through the final milestone without waiting for approval between milestones. Stay within the pre-approved limits in section 1, and stop only for the reasons listed there. Keep PROGRESS.md current so a new session can resume. Finish with the handover summary.

To resume after a usage limit or a closed session:

> Read WEATHER_DASHBOARD_SPEC.md and PROGRESS.md, then continue.
