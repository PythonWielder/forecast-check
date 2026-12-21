# The cube

An OLAP cube stores totals at every level ahead of time, so any slice is quick to read. This project gets that from one SQL statement and one file, with no cube server.

## How it works

`agg_cube` in `pipeline/transform.py` groups the fact table with `CUBE (city_key, lead_days, month, year)`. DuckDB works out all 16 combinations in one pass, from the grand total to the finest cell.

```mermaid
flowchart TD
    a["Grand total<br/>grouping_id 15"] --> c["By city<br/>7"] & l["By days ahead<br/>11"] & m["By month<br/>13"] & y["By year<br/>14"]
    c --> cl["City and days ahead<br/>3"]
    l --> cl
    c --> cm["City and month<br/>5"]
    m --> cm
    cl --> f["City, days ahead,<br/>month and year<br/>0"]
    cm --> f
    y --> f
```

The diagram shows 8 of the 16 levels. `grouping_id` adds up what has been rolled away: 8 for city, 4 for days ahead, 2 for month and 1 for year. So 5 means days ahead and year are totaled, which leaves city by month.

## Why "semi"

Source, variable and period are in every row and are never totaled. An average of a GFS miss and an official one, or of a temperature and a rain chance, has no meaning. Leaving those levels out makes the mistake impossible.

## Two rules

1. **Read one `grouping_id` at a time.** Adding rows from different levels counts the same forecasts twice.
2. **Add first, divide last.** The file stores `n`, `sum_error`, `sum_abs_error` and `sum_sq_error`. Averages come from the sums:

```sql
SELECT city_key, sum(sum_abs_error) / sum(n) AS average_miss, sqrt(sum(sum_sq_error) / sum(n)) AS rmse
FROM 'agg_cube.parquet'
WHERE grouping_id = 5 AND source_key = 'nws_mos' AND variable_key = 'temp_max' AND period = 'day'
GROUP BY city_key;
```

Averaging the averages would let a month with 20 cases count as much as one with 200.

## Why no cube server

- The fact table has about 2 million rows. DuckDB totals that in well under a second.
- A server costs money while nobody is using it, and needs patching.
- A file can be cached, versioned and checked. A test compares every one of the 16 levels with the fact table.

The Explore page reads fact rows, not the cube. Its pivot table totals whatever it is given, so feeding it rows that are already totals would double count.
