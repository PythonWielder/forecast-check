# Sources

Checked with live requests on 2026-12-20.

| Source | Endpoint | What we found |
|---|---|---|
| Official forecast | `api.weather.gov/points/{lat},{lon}`, then its `forecast`, `forecastHourly` and `forecastGridData` links | No key; needs an identifying `User-Agent`. Every call drops past hours, so a changed file is not always a new forecast |
| Airport observation | `api.weather.gov/stations/{id}/observations/latest` | Display only |
| Past GFS forecasts | `previous-runs-api.open-meteo.com/v1/forecast`, model `gfs_seamless` | Fixed offsets of 1 to 7 days. CC BY 4.0, credited on every page |
| Daily climate records | `ncei.noaa.gov/access/services/data/v1`, dataset `daily-summaries` | The newest record was 14 days old |
| MOS | `mesonet.agron.iastate.edu/cgi-bin/request/mos.py`, models `GFS` and `MEX` | `n_x` is the high at 00 UTC and the low at 12 UTC; `p12` is the rain chance for the 12 hours ending then. Returns HTTP 429 to back-to-back requests, so we wait 6 seconds between them |
| Airport reports | `mesonet.agron.iastate.edu/cgi-bin/request/asos.py`, with the raw `metar` | Station names drop the K. The remarks carry true six-hour highs (`1sTTT`) and lows (`2sTTT`) near 00, 06, 12 and 18 UTC |
| NDFD archive | `s3://noaa-ndfd-pds/wmo/` | Files found from April 16, 2020. Used from March 17, 2021 by `scripts/ndfd.py`. The lower 48 states are `YGUZ`, `YHUZ` and `YDUZ`; `98` is days 1 to 3 and `97` days 4 to 7. The nearest grid points are within 3 km. Every other grid row is stored backwards |

## Open-Meteo coverage (Fort Wayne, one-day offset, UTC)

| Value | Starts | Gaps after that |
|---|---|---|
| Temperature | 2021-03-24 | 492 of 50,328 hours |
| Rain amount | 2024-01-19 | None |
| Rain probability | 2024-10-11 | None. Not used: turning hourly chances into a daily one needs an assumption |

## Climate record completeness, 1991-01-01 to 2026-12-06 (13,124 days)

| Station | High | Low | Precipitation |
|---|---|---|---|
| Fort Wayne USW00014827 | 13,124 | 13,124 | 13,124 |
| South Bend USW00014848 | 13,123 | 13,123 | 13,113 |
| Indianapolis USW00093819 | 13,124 | 13,124 | 13,124 |
| Lafayette USW00014835 (from 1991-11-01) | 12,734 | 12,730 | 12,671 |
| Evansville USW00093817 | 13,102 | 13,103 | 13,109 |

Lafayette is complete enough to keep. Its snowfall is not: almost nothing was recorded from 1998 on, apart from 2011 to 2013.

Official highs cover 7 AM to 7 PM and lows 7 PM to 8 AM, local standard time, read from `validTime` in the gridpoint data.

Open-Meteo's free tier allows 10,000 calls a day for non-commercial use, such as a personal site without ads or subscriptions, and requires credit. Large requests count as several calls: our daily update counts as about 11.

## Software on the Explore page

[Perspective](https://perspective-dev.github.io/) (Apache 2.0) draws the pivot table and charts, and [DuckDB-Wasm](https://duckdb.org/docs/stable/clients/wasm/overview) (MIT) runs the queries. Both are served from this site, not from a third party.
