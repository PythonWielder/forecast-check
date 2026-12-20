# Method

- **Days** run midnight to midnight local standard time all year, like NOAA's records. Evansville is on Central time.
- **Error** is forecast minus observed. The average miss (MAE) is the stored sum of absolute errors divided by the count.
- **GFS days ahead** come from Open-Meteo's fixed offsets, not from one issued forecast (`lead_method = fixed_offset`). All 24 hourly values must exist, or the day is missing.
- **GFS highs and lows** are the extremes of hourly values. Those can miss the true peak, so highs lean slightly low and lows slightly high. This is not yet measured.
- **Repeat the last day** uses the newest day that was complete when the forecast was made: target date minus days ahead, minus one.
- **Long-term normal** averages the 15 days centered on the date, in earlier years only, from 1991, with at least 10 years.
- **Rain** means at least 0.01 inch in the day. Trace amounts do not count.
- **Comparisons** use only rows where every source has the same city, date and days ahead.
- NOAA values that failed its own quality checks are dropped.

## How results are checked

`scripts/independent_check.py` shares no code with the transform. It recomputes 200 random rows from raw files and checks that error grows with days ahead and that the model beats the normal. On 2026-12-20 its first run found a real mistake: normals near New Year included stray days from January 1991. After the fix, 1,000 of 1,000 rows matched across five samples.
