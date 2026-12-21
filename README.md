<div align="center">

# 🌦️ Indiana Forecast Check

**How accurate are weather forecasts in Indiana, where are they least reliable, and do human forecasters beat the models?**

[![Data last updated](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fweather.sharlay.com%2Fmarts%2Fv1%2Fmanifest.json&query=%24.built_at&label=data%20updated&color=257de0)](https://weather.sharlay.com/pipeline/)
[![Check](https://github.com/PythonWielder/forecast-check/actions/workflows/check.yml/badge.svg)](https://github.com/PythonWielder/forecast-check/actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-257de0)](LICENSE)

### [▶ See it live at weather.sharlay.com](https://weather.sharlay.com)

[![The Now page: today and tomorrow, with hourly charts of temperature, rain chance, wind and humidity](docs/img/now.png)](https://weather.sharlay.com)

| [![The Look back page: the same week compared across three years](docs/img/look-back.png)](https://weather.sharlay.com/history/) | [![The Accuracy page: error by days ahead](docs/img/accuracy.png)](https://weather.sharlay.com/accuracy/) |
|:---:|:---:|
| **Look back**<br>The same week in past years, since 1991 | **Accuracy**<br>How fast forecasts fade |

[![The Explore page: a chart of average miss by days ahead, beside panels for choosing rows, columns and filters](docs/img/explore.png)](https://weather.sharlay.com/explore/)

**Explore**<br>Pivot, chart and query more than a million scored forecasts in the browser

</div>

Weather sites show you a forecast and forget it. This one keeps every official forecast and checks it against what happened.

| At a glance | |
|---|---|
| **Data** | 935,966 forecasts checked against what happened in five cities since March 2021: 397,299 from the GFS model, 290,008 from MOS, its corrected version, and 248,659 from the National Weather Service. Two simple guesses are scored beside them (counted December 21, 2026). Daily weather records from 1991 |
| **Pipeline** | Python and DuckDB on AWS Lambda and S3. No servers, no databases |
| **Website** | TypeScript with hand-drawn SVG charts. No framework, no tracking. The Explore page adds [Perspective and DuckDB, running in the browser](docs/adr/0002-pivot-in-the-browser.md) |
| **Trust** | A second program, sharing no code with the first, recalculates random results from the raw files |
| **Upkeep** | Collects, checks and publishes itself every day. Catches up after missed days and emails when something needs a person |
| **Cost** | [About $0.11 a month](docs/COST.md), with a breaker that shuts it down if that goes wrong |

**Contents:** [What the data shows](#what-the-data-shows) · [Architecture](#architecture) · [The archive](#never-lose-a-forecast) · [Can you trust it?](#can-you-trust-the-numbers) · [Data model](#data-model) · [Cost breaker](#a-project-that-cant-run-up-a-bill) · [Decisions](#decisions-and-trade-offs) · [Run it](#run-it-yourself) · [Status](#status)

## What the data shows

These are results for **GFS, NOAA's global computer model**, and **MOS, which corrects GFS with each airport's own history**. The **National Weather Service forecast**, which people edit, is compared with both.

### People beat the models, every day out

![Average miss on the high by days ahead. The Weather Service grows from 2.3 degrees at one day to 4.6 at six, below MOS and the GFS model, which grow from 2.9 to 5.3](docs/img/people-and-models.svg)

One day ahead, the official forecast misses the high by 2.3°, against 2.9° for both computer forecasts. Six days ahead it's 4.6° against 5.3°. The lead holds for lows too, over about 10,000 matched cases for each day ahead.

It isn't a perfectly even race. Forecasters had information up to 12 hours newer than MOS did. GFS had a [head start](docs/METHODOLOGY.md) of up to 12 hours on the forecasters, and still lost.

### 1. A week ahead, the model still beats a good guess, but by much less

![Average miss by days ahead. GFS grows from 2.9 degrees at one day to 5.9 at seven, and MOS is nearly the same. The long-term normal misses by 7.8 and repeating the last day by 8.5 to 10.6](docs/img/error-by-lead.svg)

One day ahead, GFS misses the daytime high by 2.9° on average. Seven days ahead it misses by 5.9°, while simply using the long-term normal for the date misses by 7.8°.

MOS helps most two to four days out, by 0.2° to 0.3°. GFS has [a head start](docs/METHODOLOGY.md) in this comparison, because its archived values were forecast later than the matching MOS.

### 2. It runs too cold in spring

![Average error by month. Highs are 3.7 degrees too cold in April and close to right in August. Lows are up to 3.0 degrees too warm in November](docs/img/bias-by-month.svg)

In April, highs come in 3.7° too cold on average, counting forecasts from one to seven days ahead. In August the lean nearly disappears. Part of the gap comes from [reading hourly values](docs/METHODOLOGY.md), which can miss the true peak.

### 3. Indianapolis is the easiest city, Lafayette the hardest

![Average miss three days ahead: Lafayette 4.0, South Bend 4.0, Evansville 3.9, Fort Wayne 3.6, Indianapolis 3.4 degrees](docs/img/error-by-city.svg)

### 4. A rain forecast a week out is roughly a coin flip

![Share of predicted wet days that were wet: 76 percent one day ahead, falling to 46 percent seven days ahead](docs/img/rain-when-forecast.svg)

When the model calls for rain tomorrow, it rains 76% of the time. Seven days out, 46%. Rain means at least 0.01 inch, and rain forecasts start in January 2024.

<sub>Charts drawn December 21, 2026; the dates are on each one. Highs cover 7 AM to 7 PM and lows 7 PM to 8 AM, as on the [Accuracy page](https://weather.sharlay.com/accuracy/). The rain chart uses NOAA's midnight-to-midnight day. Redraw them with `python scripts/readme_charts.py data`.</sub>

## Architecture

```mermaid
flowchart LR
    subgraph gov["Public data"]
        nws["Weather Service<br/>official forecast"]
        om["Open-Meteo<br/>past GFS forecasts"]
        iem["Iowa State archive<br/>MOS, airport reports"]
        noaa["NOAA<br/>daily records"]
    end

    subgraph aws["AWS"]
        job["Refresh<br/>every hour"]
        col["Collect<br/>every day"]
        tr["Transform<br/>DuckDB, every day"]
        health["Health check<br/>every day"]
        raw[("S3 raw<br/>kept forever")]
        live[("S3 live<br/>latest forecast")]
        marts[("S3 marts<br/>checked results")]
        cf["CloudFront"]
    end

    you(["🧭 Visitor's browser"])
    mail(["✉️ Email if it needs a person"])

    nws --> job
    job --> raw
    job --> live
    om --> col
    iem --> col
    noaa --> col
    col --> raw
    raw --> tr --> marts
    marts --> health --> live
    health --> mail
    live --> cf
    marts --> cf
    cf --> you

    classDef sky fill:#9ccfee,stroke:#1a2747,color:#1a2747
    classDef data fill:#f3f8fc,stroke:#1a2747,color:#1a2747
    classDef warm fill:#e2764a,stroke:#1a2747,color:#1a2747
    class job,col,health,cf,tr sky
    class raw,live,marts,nws,om,iem,noaa data
    class you,mail warm
```

All four jobs are small Lambda functions on a schedule. If a day is missed, the next run collects it. If a check fails, the last good results stay up and the [Pipeline page](https://weather.sharlay.com/pipeline/) says so. Visitors never call the Weather Service, so the site keeps working when it's down.

## Never lose a forecast

The Weather Service only publishes its current forecast. Once replaced, its API won't give the old one back, so the archive has to catch each one.

```mermaid
sequenceDiagram
    autonumber
    participant s as Scheduler
    participant j as Hourly job
    participant w as Weather Service
    participant r as S3 raw
    participant l as Live file

    s->>j: Seven minutes past the hour
    loop Five cities, three products
        j->>w: Latest forecast?
        w-->>j: Forecast
        alt New or changed
            j->>r: Save it untouched
        else Same as last hour
            j->>j: Skip it
        end
        j->>j: Check units and ranges
    end
    j->>l: Replace with what passed
```

Three details matter here:

- **Save first, understand second.** If the format changes, the raw file is still kept, even though the site won't show it.
- **A shorter file isn't a new forecast.** The service drops past hours on every call. The job compares individual values, so only real changes are stored.
- **One failure stays small.** If one city fails, it keeps its last good forecast with its original time, and the page says when that gets old.

## Can you trust the numbers?

Comparing forecasts with reality is easy to get subtly wrong, so every rule is [written down](docs/METHODOLOGY.md) and tested.

```mermaid
flowchart LR
    raw[("Raw files")] --> a["Transform<br/>DuckDB"] --> fact[("Results")]
    raw --> b["Independent check<br/>plain Python"]
    fact -- "400 random rows" --> cmp{"Same<br/>answer?"}
    b --> cmp
    cmp -- "Yes" --> ok["Publish"]
    cmp -- "No" --> fix["Find out why"]

    classDef good fill:#cfe5ae,stroke:#1d2a24,color:#1d2a24
    classDef bad fill:#f2c078,stroke:#1d2a24,color:#1d2a24
    class ok good
    class fix bad
```

It has earned its place twice. On the first run, one row in 200 differed, because long-term normals near New Year included stray days from January 1991. Later, one row differed by 0.0005°: good airport readings were being thrown out when NOAA's record for the day before was missing. Both times the calculation was fixed, not the check.

Some traps it has to avoid:

| Trap | What happens here |
|---|---|
| NOAA's day ignores daylight saving | Days run midnight to midnight standard time, tested on both clock changes |
| Evansville is on Central time | Tested separately from the other four cities |
| A baseline that peeks at the future | "Repeat the last day" uses only days that were over when the forecast was made |
| Comparing different days | Sources are compared only on the same city, date and days ahead |
| Filling gaps | Missing data stays missing |
| Faulty sensors | An airport once reported 124° in April. Readings that jump away and back are dropped, and NOAA's record has the last word |

## Data model

One row per source, city, variable, date and days ahead.

```mermaid
erDiagram
    DIM_CITY ||--o{ FACT_VERIFICATION : "where"
    DIM_DATE ||--o{ FACT_VERIFICATION : "which day"
    DIM_SOURCE ||--o{ FACT_VERIFICATION : "who said so"
    DIM_VARIABLE ||--o{ FACT_VERIFICATION : "high, low or rain"
    DIM_LEAD ||--o{ FACT_VERIFICATION : "days ahead"
    FACT_VERIFICATION {
        double forecast_value
        double observed_value
        double error
        double abs_error
        double sq_error
        string raw_key "the file it came from"
    }
```

The [data model](docs/DATA_MODEL.md) explains every column, and [the cube](docs/CUBE.md) shows how totals at all 16 levels come from one statement.

Charts read stored sums and counts and divide at the last moment, because averaging averages gives wrong answers.

## A project that can't run up a bill

AWS has no spending cap, and its billing data arrives hours late. So this watches usage too, which shows up in minutes.

```mermaid
flowchart LR
    usage["A job runs far<br/>more than normal"] --> one["Pause that job"]
    proj["Project reaches<br/>$10 in a month"] --> some["Pause all jobs<br/>except the archive"]
    acct["Whole account<br/>reaches $21"] --> all["Pause everything,<br/>take the site offline"]
    one --> mail["Email, then wait<br/>for a person"]
    some --> mail
    all --> mail

    classDef low fill:#cfe5ae,stroke:#1d2a24,color:#1d2a24
    classDef mid fill:#f2c078,stroke:#1d2a24,color:#1d2a24
    classDef high fill:#cf3421,stroke:#1d2a24,color:#ffffff
    class one low
    class some mid
    class all high
```

Website traffic is on CloudFront's Free flat-rate plan, which has no overage charges. Pausing a single job was tested against the real system: it stopped within 5 seconds of the alarm. The two larger shutdowns have not been triggered for real, because the last one takes the site offline.

## Decisions and trade-offs

| Decision | Why | What it costs |
|---|---|---|
| **Files instead of a database** | Nothing to run, patch or pay for while idle | Small daily updates need their own rules, tested to equal a full rebuild |
| **Keep raw data forever** | Any result can be rebuilt, and any rule can change later | Storage grows slowly |
| **Charts drawn by hand in SVG** | The site's JavaScript stays small and nothing can break upstream | Each new chart type is work |
| **Rain totals shown in the blocks they arrive in** | Splitting six hours into six bars would invent detail | Less smooth charts |
| **Schedules in AWS, not GitHub** | GitHub turns off schedules in quiet public repositories | Two places to look |
| **Infrastructure applied by hand** | The public repository can't change the hosting | A manual step |

## Run it yourself

Needs Node.js 26. No AWS account: it uses saved sample data.

```bash
cd web
npm ci
npm run build
node serve.mjs        # http://localhost:4173
```

To rebuild the results from scratch, with Python 3.13 or newer:

```bash
pip install -r requirements-dev.txt
python scripts/backfill.py openmeteo ghcn mos asos   # about an hour: it's polite to the free APIs
python -m pipeline.transform rebuild data
python scripts/independent_check.py data
```

```text
config/locations.yml     the five cities
pipeline/refresh.py      hourly job: archive and live forecast
pipeline/collect.py      daily job: every other source, with catch-up
pipeline/transform.py    raw files to results, with data checks
pipeline/health.py       daily job: status page and emails
scripts/                 backfill, NOAA's forecast archive, independent check, publishing
infra/                   cost breaker, hosting and jobs, as CloudFormation
web/                     the site and its browser tests
docs/                    architecture, data model, method, sources, operations, cost and decisions
```

Every push runs the Python tests, checks the infrastructure templates, and opens the site in a real browser at desktop and phone sizes, including outages, stale data and accessibility.

## Status

| | |
|---|---|
| ✅ Working | Hourly forecast and archive, today and tomorrow charts, look back to 1991, every past forecast for any day since 2021, people against models since 2021, accuracy by days ahead, city, month and rain chance, daily updates, pipeline status page, cost breaker, a pivot explorer with SQL in the browser |
| 🔨 Later | Compare the first real AWS bill with the estimate, and our own archive with NOAA's once both cover the same 30 days |

Details are in [PROGRESS.md](PROGRESS.md) and [the full plan](WEATHER_DASHBOARD_SPEC.md). 

**Read more:** [architecture](docs/ARCHITECTURE.md) · [data model](docs/DATA_MODEL.md) · [the cube](docs/CUBE.md) · [method](docs/METHODOLOGY.md) · [sources](docs/SOURCES.md) · [operations](docs/OPERATIONS.md) · [cost](docs/COST.md) · [decisions](docs/adr/README.md)

**How it was built:** by Claude Code, working from [the plan](WEATHER_DASHBOARD_SPEC.md). The results were checked with the independent recalculation, the 30-day failure simulation and the browser tests described above.

**Known limits:** five airports, not all of Indiana. NOAA's daily records arrive about two weeks late. Lafayette has almost no snowfall records since 1998.

---

<div align="center">

Made in Fort Wayne, Indiana, by [Dan Sharlay](https://dan.sharlay.com) with [Claude Code](https://claude.com/claude-code).<br>
Forecasts and records: National Weather Service and NOAA. Past model forecasts: [Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), summarized here.<br>
Code: [MIT License](LICENSE). Data and bundled libraries keep [their own terms](docs/SOURCES.md).<br>
Not affiliated with or endorsed by NOAA or the National Weather Service. For warnings, use [weather.gov](https://www.weather.gov).

</div>
