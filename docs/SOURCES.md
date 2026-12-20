# Sources

Checked with live requests on 2026-12-20.

| Source | Endpoint | What we found |
|---|---|---|
| Official forecast | `api.weather.gov/points/{lat},{lon}`, then its `forecast`, `forecastHourly` and `forecastGridData` links | No key; needs an identifying `User-Agent`. Every call drops past hours, so a changed file is not always a new forecast |
| Airport observation | `api.weather.gov/stations/{id}/observations/latest` | Display only |
| Past GFS forecasts | `previous-runs-api.open-meteo.com/v1/forecast`, model `gfs_seamless` | Fixed offsets of 1 to 7 days. CC BY 4.0, credited on every page |
| Daily climate records | `ncei.noaa.gov/access/services/data/v1`, dataset `daily-summaries` | The newest record was 14 days old |
| GFS MOS | `mesonet.agron.iastate.edu/cgi-bin/request/mos.py`, models `GFS` and `MEX` | Returns HTTP 429 to back-to-back requests. Not used yet |
| NDFD archive | `s3://noaa-ndfd-pds/wmo/` | Files found from April 16, 2020. Not used yet |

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

Still to verify: Open-Meteo's current free-tier limits, and the exact hours official highs and lows cover.
