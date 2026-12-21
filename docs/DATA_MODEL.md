# Data model

A star schema in Parquet, rebuilt by `pipeline/transform.py` and published with every update. The [manifest](https://weather.sharlay.com/marts/v1/manifest.json) lists the current files. They are public, so you can query them from anywhere.

```mermaid
erDiagram
    DIM_CITY ||--o{ FACT_VERIFICATION : city_key
    DIM_DATE ||--o{ FACT_VERIFICATION : target_date
    DIM_SOURCE ||--o{ FACT_VERIFICATION : source_key
    DIM_VARIABLE ||--o{ FACT_VERIFICATION : variable_key
    DIM_LEAD ||--o{ FACT_VERIFICATION : lead_days
    DIM_CITY {
        text city_key PK
        text city_name
        text station_id
        text time_zone
        text region
    }
    DIM_DATE {
        date date_key PK
        int year
        int month
        text season
    }
    DIM_SOURCE {
        text source_key PK
        text source_name
        text kind
        text attribution
    }
    DIM_VARIABLE {
        text variable_key PK
        text unit
        text metric_family
    }
    DIM_LEAD {
        int lead_days PK
        text lead_band
    }
```

**Grain:** one row per source, city, variable, target date, period and days ahead. A check fails the update if any combination appears twice. On December 21, 2026 the table had 1,950,047 rows.

## fact_verification

| Column | Meaning |
|---|---|
| `source_key` | `nws_official`, `nws_mos`, `openmeteo_gfs`, `persistence` or `climatology` |
| `city_key` | For example `fort-wayne` |
| `variable_key` | `temp_max` and `temp_min` in °F, `precip_prob` from 0 to 1, `precip_event` as 0 or 1 |
| `target_date` | The day the forecast is about |
| `lead_days` | Days ahead, 1 to 7 |
| `period` | `daily`, `day` or `night`. See [the time windows](METHODOLOGY.md#time-windows) |
| `issued_at_utc` | When the forecast was issued. Empty for GFS and the two computed baselines |
| `lead_method` | `issue_date`, or `fixed_offset` for GFS |
| `ingest_method` | How we got the row: for example `live` from our own archive, `ndfd` from NOAA's, or `computed` |
| `forecast_value` | What was forecast |
| `observed_value` | What happened. For `precip_prob` it is 1 when it rained and 0 when it did not |
| `error` | Forecast minus observed. Above zero is too warm or too wet |
| `abs_error`, `sq_error` | The error without its sign, and squared |
| `raw_key` | The raw file the forecast came from. For baselines, the observation's file |

## Other published files

| File | What it is |
|---|---|
| `agg_cube.parquet` | Sums and counts at every grouping level. See [CUBE.md](CUBE.md) |
| `explore.parquet` | The day and night fact rows with fewer columns, for the Explore page. `common` marks cases every forecaster covered |
| `accuracy.json`, `charts.json`, `track.json`, `misses.json` | What the fixed charts read |
| `days_{city}_{year}.json` | Every forecast for each day, for the Look back page |
| `observed_{city}.json` | Daily records since 1991 |

## Try it

With [DuckDB](https://duckdb.org) installed, take the current `fact_verification.parquet` address from the manifest:

```sql
SELECT source_key, lead_days, round(avg(abs_error), 2) AS average_miss, count(*) AS cases
FROM 'https://weather.sharlay.com/marts/v1/<version>/fact_verification.parquet'
WHERE variable_key = 'temp_max' AND period = 'day'
GROUP BY ALL ORDER BY lead_days, average_miss;
```

This averages every row each source has. To compare sources fairly, keep only the cases they share, as [METHODOLOGY.md](METHODOLOGY.md#comparing) explains.
