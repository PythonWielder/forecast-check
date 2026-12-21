# 4. Fixed windows in local standard time

Decided 2026-12-20.

**Situation.** NOAA's climate day ignores daylight saving. Official highs and lows cover their own windows, not midnight to midnight.

**Decision.** Use standard time all year. Score each forecast against the window it was made for: `daily`, `day` or `night`.

**Result.** Like is compared with like, on both clock changes and in Evansville's time zone. Readers have to be told that a day here is not always midnight to midnight.
