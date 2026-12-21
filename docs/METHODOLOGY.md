# Method

## Time windows

All windows use local standard time, all year. Evansville is on Central time; the other four cities are on Eastern.

| Window | Covers | Used for |
|---|---|---|
| `daily` | Midnight to midnight, like NOAA's climate records | GFS against official daily records |
| `day` | Highs 7 AM to 7 PM. Rain 12 to 24 UTC | Every source, on the Accuracy page |
| `night` | Lows 7 PM to 8 AM. Rain 0 to 12 UTC | Every source, on the Accuracy page |

```mermaid
gantt
    title One date in local standard time
    dateFormat YYYY-MM-DD HH:mm
    axisFormat %H:%M
    section daily
    Midnight to midnight :2026-01-10 00:00, 2026-01-11 00:00
    section night
    Low, 7 PM the evening before to 8 AM :2026-01-09 19:00, 2026-01-10 08:00
    section day
    High, 7 AM to 7 PM :2026-01-10 07:00, 2026-01-10 19:00
```

- `day` and `night` are the windows official forecasts and MOS use. The gridpoint data confirms them: each high starts at 7 AM standard time and lasts 13 hourly values, each low at 7 PM and lasts 14.
- **A night belongs to the date it ends on.** Tonight's low is therefore a forecast for tomorrow, one day ahead.
- Rain chance comes from the official 12-hour periods, which run 6 to 6 by the clock on the wall. They are scored on the fixed UTC windows, so in summer the two differ by an hour.

## Days ahead

Days ahead is the target date minus the issue date.

| Source | Issue used each day |
|---|---|
| Official forecast | The copy in force at 12:00 UTC: 7 AM Eastern standard time. If our newest copy was issued more than 18 hours earlier, the day is left as a gap |
| MOS | The 00 UTC run, the newest one available by 12:00 UTC. Short-range MOS for 1 and 2 days ahead, extended MOS for 3 to 7 |
| GFS model | No issue time. Open-Meteo supplies the value forecast a fixed 1 to 7 days before each hour (`lead_method = fixed_offset`) |
| Repeat the last day | The newest day complete when the forecast was made: target minus days ahead, minus one |
| Long-term normal | The 15 days centered on the date, in earlier years only, with at least 10 years. From 1991 for `daily`, from 2010 for `day` and `night` |

## What really happened

- `daily` uses NOAA's climate records. Values that failed NOAA's own checks are dropped. NOAA runs about two weeks behind, so the last 60 days are fetched again every day.
- `day` and `night` use airport reports. Reports can miss the true peak between them, so the six-hour high and low that airports also send are included when all six hours are inside the window.
- Faulty readings are dropped: more than 15 degrees above or below both the 3 hours before and the 3 hours after. A front or storm survives this, because one side agrees. Once NOAA's record arrives, an airport high more than 2 degrees above it, or a low more than 2 degrees below it, is dropped too. In the first build, the first rule caught most faults, including a reported 124 degrees in Fort Wayne on 2023-04-01, and the second caught 22 of about 61,600 values.
- A high or low needs all but one hour of its window. A dry result needs every hour; a wet one needs only the rain.
- Rain means at least 0.01 inch. Trace amounts do not count.

## Comparing

- Charts use only rows where every source has the same city, date and days ahead.
- The official forecast has its own track record, shown after 30 cases. It is never filled in with GFS, MOS or anything else.
- A source with nothing new for 14 days leaves the current comparison by itself.
- GFS highs and lows are the extremes of hourly values, so they lean slightly toward missing the peak.
- **GFS has a head start on MOS.** A GFS value "one day ahead" was forecast 24 hours before that hour. The MOS high one day ahead was issued 36 to 43 hours before the same afternoon. Read small GFS wins with that in mind.
- The [Explore page](https://weather.sharlay.com/explore/) reads the same scored rows, without the midnight-to-midnight ones. Its `all_sources` column marks the cases every forecaster covered, which is what the people-against-models chart uses. Tests compare its ready-made views with that chart's own numbers.

## How results are checked

1. Every update runs the checks listed on the [Pipeline page](https://weather.sharlay.com/pipeline/). If one fails, nothing is published.
2. `scripts/independent_check.py` shares no code with the pipeline. It recomputes 100 random rows from each source straight from raw files. Its first run, on 2026-12-20, found a real mistake: normals near New Year included stray days from January 1991.
3. A simulation runs 30 days with outages, a changed format, missed days and repeated runs. The result must equal 30 clean days, and a full rebuild must equal the daily updates.

## Totals and charts

- `agg_cube.parquet` holds counts and sums for every combination of city, days ahead, month and year. `grouping_id` says which of those are rolled up: 8 for city, 4 for days ahead, 2 for month and 1 for year, added together. Always read one `grouping_id` at a time. A test compares all 16 levels with the results table.
- **Warm or cold by month** scores each source on all of its own forecasts, 1 to 7 days ahead together. A source joins once it has all twelve months.
- **Rain chances** are rounded to the nearest 10% and compared with how often it rained. A point needs 30 forecasts.
- **People against models** uses only cases that the official forecast, MOS and GFS all forecast. A day ahead is shown once it has 100 of them.
- **Biggest misses** lists each date once per city and source, at the lead that missed most.

## Official forecasts from before December 2026

Our own archive starts on December 20, 2026. Earlier official forecasts come from NOAA's National Digital Forecast Database (NDFD) archive.

- **Same rule as ours:** the newest copy issued by 12:00 UTC, at most 18 hours old.
- **Same point:** the grid point nearest each airport.
- **Six days ahead, not seven.** At that hour NOAA's files do not reach day 7 yet. It stays blank.
- **Whole degrees.** NOAA stores whole Fahrenheit degrees as tenths of a kelvin, so values are rounded back.
- **Our own copy always wins** where both exist. `ingest_method` says which one was used.
- **Three days are missing** because NOAA's files are cut short: May 21, 2021, January 31, 2022 and September 23, 2023.
- **Not an even race.** Forecasters had up to 12 hours newer information than the MOS run, and GFS values were forecast up to 12 hours later than the official ones.
- **Still to do:** compare the two copies once at least 30 days exist in both.
