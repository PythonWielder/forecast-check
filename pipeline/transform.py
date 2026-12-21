"""Raw files to published results.

    python -m pipeline.transform rebuild data      everything, from data/raw
    python -m pipeline.transform update data       only what arrived since the last good run

Both give the same answer: each saved value keeps its newest copy, whatever order the files are read in.
"""
import json
import os
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

import duckdb

try:
    from pipeline import parse
except ImportError:  # in Lambda the modules sit side by side
    import parse

STATE_KEY = "state/transform.json"
LOOK_BACK = 3  # days of raw files an update reads again before the last good run
ENDED_DAYS = 14  # a source with nothing newer than this leaves the current comparisons
KEEP_VERSIONS = 3

# key, name, kind, credit, what it is compared on
SOURCES = [
    ("nws_official", "National Weather Service", "official", "National Weather Service, api.weather.gov"),
    ("nws_mos", "MOS (corrected model)", "statistical", "NWS MOS from NOAA GFS, via Iowa Environmental Mesonet"),
    ("openmeteo_gfs", "GFS model", "model", "Open-Meteo.com (CC BY 4.0), from NOAA GFS"),
    ("persistence", "Repeat the last day", "baseline", "Computed from NOAA daily records and airport reports"),
    ("climatology", "Long-term normal", "baseline", "Computed from NOAA daily records since 1991 and airport reports since 2010"),
]
VARIABLES = [
    ("temp_max", "degF", "continuous"),
    ("temp_min", "degF", "continuous"),
    ("precip_event", "0 or 1", "event"),
    ("precip_prob", "0 to 1", "probability"),
]
FORECAST = """source_key TEXT, city_key TEXT, period TEXT, variable_key TEXT, target_date DATE, lead_days INT, value DOUBLE,
    issued_at_utc TIMESTAMP, lead_method TEXT, ingest_method TEXT, fetched_at TEXT, raw_key TEXT"""
OBSERVATION = "city_key TEXT, obs_date DATE, period TEXT, variable_key TEXT, value DOUBLE, fetched_at TEXT, raw_key TEXT"
DETAIL = """city_key TEXT, issued_at_utc TIMESTAMP, fetched_at_utc TIMESTAMP, valid_from_utc TIMESTAMP, hours INT, variable TEXT,
    value DOUBLE, text TEXT, unit TEXT, raw_key TEXT"""


def load(db, table, rows):
    """Bulk insert by column; executemany is far too slow for this many rows."""
    for start in range(0, len(rows), 200_000):
        names = [d[0] for d in db.execute(f"SELECT * FROM {table} LIMIT 0").description]
        columns = [[str(v) if isinstance(v, (date, datetime)) else v for v in column] for column in zip(*rows[start:start + 200_000])]
        types = {d[0]: d[1] for d in db.execute(f"DESCRIBE {table}").fetchall()}
        picks = ", ".join(f"unnest(${i + 1})::{types[n]} AS {n}" for i, n in enumerate(names))
        db.execute(f"INSERT INTO {table} SELECT {picks}", columns)


class Reader:
    """Reads raw files into rows. A file it cannot read is set aside and reported; the rest carry on."""

    def __init__(self, folder, cities, now, since=None):
        self.folder, self.now, self.since = Path(folder), now, since
        self.offsets = {c["city_key"]: c["standard_offset_hours"] for c in cities}
        self.quarantined = []

    def files(self, source, product="*"):
        for path in parse.raw_paths(self.folder, source, product, self.since):
            try:
                raw = parse.Raw(path, self.folder)
                if raw.city in self.offsets:
                    yield raw
            except Exception as e:
                self.set_aside(path.as_posix(), e)

    def set_aside(self, key, error):
        self.quarantined.append(f"{key}: {type(error).__name__} {error}"[:200])

    def rows(self, source, parser, product="*"):
        out = []
        for raw in self.files(source, product):
            try:
                out += list(parser(raw, self.offsets[raw.city]))
            except Exception as e:
                self.set_aside(raw.key, e)
        return out

    def observations(self):
        return self.rows("ghcn_snow", parse.ghcn) + self.rows("ghcn_daily", parse.ghcn) + self.rows("iem_asos", parse.asos)

    def forecasts(self):
        out, groups = self.rows("iem_mos", parse.mos), {}
        for raw in self.files("openmeteo_gfs"):
            groups.setdefault((raw.city, "" if raw.backfill else raw.key), []).append(raw)
        for (city, key), raws in sorted(groups.items()):
            try:
                out += list(parse.openmeteo(raws, self.offsets[city]))
            except Exception as e:
                self.set_aside(key or raws[0].key, e)
        return out + self.rows("nws_official", parse.ndfd, "ndfd") + self.official()

    def official(self):
        grids, texts, out = {}, {}, []
        for product, group in (("grid", grids), ("forecast", texts)):
            for raw in self.files("nws_official", product):
                del raw.body
                group.setdefault(raw.city, []).append(raw)
        for city in sorted(grids.keys() | texts.keys()):
            files = grids.get(city, []) + texts.get(city, [])
            day, days = min(parse.naive(r.fetched) for r in files).date(), []
            if self.since:
                day = max(day, self.since + timedelta(days=1))  # the copy in force at noon UTC may be from the day before
            while parse.utc(day, parse.STANDARD_HOUR) + timedelta(minutes=30) <= self.now.replace(tzinfo=None):
                days.append(day)
                day += timedelta(days=1)
            try:
                out += list(parse.official(grids.get(city, []), texts.get(city, []), self.offsets[city], days))
            except Exception as e:
                self.set_aside(f"nws_official/{city}", e)
        return out

    def details(self):
        """(day saved, rows) for one gridpoint file at a time, in order of day."""
        for raw in self.files("nws_official", "grid"):
            try:
                rows = list(parse.detail(raw))
            except Exception as e:
                self.set_aside(raw.key, e)
                continue
            yield raw.key.split("ingest_date=")[1][:10], rows


def curate(db, root, reader):
    """Merge new rows into the private curated files. Returns the files it changed."""
    changed = []
    curated = Path(root) / "curated"
    for table, columns, grain, parts, rows in (
        ("forecast", FORECAST, "source_key, city_key, period, variable_key, target_date, lead_days, ingest_method",
         ("source_key", "year(target_date)"), reader.forecasts),
        ("observation", OBSERVATION, "city_key, obs_date, period, variable_key", ("'observed'", "year(obs_date)"), reader.observations),
    ):
        db.execute(f"CREATE OR REPLACE TABLE fresh ({columns})")
        load(db, "fresh", rows())
        touched = db.execute(f"SELECT DISTINCT {parts[0]}, {parts[1]} FROM fresh ORDER BY ALL").fetchall()
        saved = list((curated / table).rglob("*.parquet")) if (curated / table).exists() else []
        if saved:
            names = ", ".join(c.split()[0] for c in columns.split(","))
            db.execute(f"INSERT INTO fresh SELECT {names} FROM read_parquet(?, hive_partitioning = false)", [[p.as_posix() for p in saved]])
        db.execute(f"""CREATE OR REPLACE TABLE {table} AS SELECT * FROM fresh
                       QUALIFY row_number() OVER (PARTITION BY {grain} ORDER BY fetched_at DESC, raw_key DESC) = 1""")
        for name, year in touched:
            folder = curated / table / (f"source={name}" if table == "forecast" else "") / f"year={year}"
            folder.mkdir(parents=True, exist_ok=True)
            where = f"{parts[0]} = '{name}' AND {parts[1]} = {year}"
            db.execute(f"COPY (SELECT * FROM {table} WHERE {where} ORDER BY {grain}) TO '{(folder / 'data.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
            changed.append(folder / "data.parquet")
    db.execute("DROP TABLE fresh")
    for day, files in groupby(reader.details(), key=lambda d: d[0]):
        folder = curated / f"forecast_detail/source=nws_official/year={day[:4]}"
        folder.mkdir(parents=True, exist_ok=True)
        db.execute(f"CREATE OR REPLACE TABLE detail ({DETAIL})")
        for _, rows in files:
            load(db, "detail", rows)
        db.execute(f"COPY (SELECT * FROM detail ORDER BY city_key, variable, fetched_at_utc, valid_from_utc) TO '{(folder / day).as_posix()}.parquet' (FORMAT PARQUET, COMPRESSION ZSTD)")
        changed.append(folder / f"{day}.parquet")
    db.execute("DROP TABLE IF EXISTS detail")
    return changed


FACT_SQL = """
-- File names are long and repeat on millions of rows, so keep each once. Without this the job runs out of disk in Lambda
CREATE TYPE file_name AS ENUM (SELECT DISTINCT raw_key FROM (SELECT raw_key FROM forecast UNION ALL SELECT raw_key FROM observation) WHERE raw_key IS NOT NULL ORDER BY raw_key);

CREATE TABLE observed AS
    SELECT city_key, obs_date, period, CASE variable_key WHEN 'precip' THEN 'precip_event' ELSE variable_key END AS variable_key,
           CASE variable_key WHEN 'precip' THEN (value >= 0.01)::DOUBLE ELSE value END AS value, raw_key::file_name AS raw_key
    FROM observation o WHERE value IS NOT NULL AND variable_key <> 'snow'
    -- Airport values must fit NOAA's official record once it arrives: no daytime high above that day's, no overnight low below both days'
    AND NOT EXISTS (FROM observation n WHERE n.city_key = o.city_key AND n.period = 'daily' AND n.obs_date = o.obs_date
                    AND o.period = 'day' AND o.variable_key = 'temp_max' AND n.variable_key = 'temp_max' AND o.value > n.value + 2)
    AND NOT EXISTS (FROM observation n JOIN observation b ON b.city_key = n.city_key AND b.period = 'daily' AND b.variable_key = 'temp_min' AND b.obs_date = n.obs_date - 1
                    WHERE n.city_key = o.city_key AND n.period = 'daily' AND n.obs_date = o.obs_date
                    AND o.period = 'night' AND o.variable_key = 'temp_min' AND n.variable_key = 'temp_min'
                    AND o.value < n.value - 2 AND o.value < b.value - 2);  -- not least(), which ignores a missing record

CREATE TABLE target AS
    SELECT * FROM observed WHERE obs_date >= (SELECT min(target_date) FROM forecast WHERE source_key = 'openmeteo_gfs');

-- Normal for a date: the 15 days centered on it, in earlier years only.
-- First add up each center date's window, cut off at its own New Year for the newest year, so nothing from the target's year gets in
CREATE TABLE center AS
    WITH kinds AS (SELECT DISTINCT city_key, period, variable_key FROM target),
    days AS (SELECT unnest(generate_series(DATE '1991-01-01', (SELECT max(obs_date) FROM observed), INTERVAL 1 DAY))::DATE AS day),
    spine AS (
        SELECT k.*, d.day, o.value FROM kinds k CROSS JOIN days d
        LEFT JOIN observed o ON o.city_key = k.city_key AND o.period = k.period AND o.variable_key = k.variable_key AND o.obs_date = d.day
        WHERE d.day >= CASE k.period WHEN 'daily' THEN DATE '1991-01-01' ELSE DATE '2010-01-01' END)
    SELECT city_key, period, variable_key, day,
           sum(value) OVER around AS full_sum, count(value) OVER around AS full_n, full_sum AS cut_sum, full_n AS cut_n
    FROM spine
    WINDOW around AS (PARTITION BY city_key, period, variable_key ORDER BY day ROWS BETWEEN 7 PRECEDING AND 7 FOLLOWING);
UPDATE center SET cut_sum = c.s, cut_n = c.n FROM (
    SELECT a.city_key, a.period, a.variable_key, a.day, sum(o.value) AS s, count(o.value) AS n
    FROM center a LEFT JOIN observed o ON o.city_key = a.city_key AND o.period = a.period AND o.variable_key = a.variable_key
        AND o.obs_date BETWEEN a.day - 7 AND a.day + 7 AND year(o.obs_date) = year(a.day)
        AND o.obs_date >= CASE a.period WHEN 'daily' THEN DATE '1991-01-01' ELSE DATE '2010-01-01' END
    WHERE month(a.day) = 12 AND day(a.day) > 24 GROUP BY ALL) c
WHERE center.city_key = c.city_key AND center.period = c.period AND center.variable_key = c.variable_key AND center.day = c.day;
CREATE TABLE normal AS
    SELECT t.city_key, t.obs_date, t.period, t.variable_key,
           sum(CASE back.years WHEN 1 THEN c.cut_sum ELSE c.full_sum END) / sum(CASE back.years WHEN 1 THEN c.cut_n ELSE c.full_n END) AS value
    FROM target t CROSS JOIN range(1, 61) AS back(years)
    JOIN center c ON c.city_key = t.city_key AND c.period = t.period AND c.variable_key = t.variable_key
     AND c.day = (t.obs_date - to_years(back.years::INT))::DATE
    WHERE CASE back.years WHEN 1 THEN c.cut_n ELSE c.full_n END > 0
    GROUP BY ALL HAVING count(*) >= 10;

CREATE TABLE candidate AS
    -- One official history: our own copy first, the NDFD archive only where we have none. Nothing else ever fills a gap
    SELECT source_key, city_key, period, variable_key, target_date, lead_days, value, issued_at_utc, lead_method, ingest_method, raw_key::file_name AS raw_key
    FROM forecast
    QUALIFY row_number() OVER (PARTITION BY source_key, city_key, period, variable_key, target_date, lead_days
                               ORDER BY CASE ingest_method WHEN 'live' THEN 0 ELSE 1 END) = 1
    UNION ALL
    -- The issue day is not over when the forecast is made, so the latest complete day is the one before it
    SELECT 'persistence', t.city_key, t.period, t.variable_key, t.obs_date, l.lead, o.value, NULL, 'issue_date', 'computed', o.raw_key
    FROM target t CROSS JOIN range(1, 8) AS l(lead)
    JOIN observed o ON o.city_key = t.city_key AND o.period = t.period AND o.variable_key = t.variable_key AND o.obs_date = t.obs_date - l.lead::INT - 1
    UNION ALL
    SELECT 'climatology', n.city_key, n.period, CASE n.variable_key WHEN 'precip_event' THEN 'precip_prob' ELSE n.variable_key END,
           n.obs_date, l.lead, n.value, NULL, 'issue_date', 'computed', t.raw_key
    FROM normal n JOIN target t USING (city_key, obs_date, period, variable_key) CROSS JOIN range(1, 8) AS l(lead);

DROP TABLE forecast;  -- candidate holds what is needed from here on

CREATE TABLE fact_verification AS
    SELECT f.source_key, f.city_key, f.variable_key, f.target_date, f.lead_days::INT AS lead_days, f.period,
           f.issued_at_utc, f.lead_method, f.ingest_method,
           f.value AS forecast_value, t.value AS observed_value,
           f.value - t.value AS error, abs(f.value - t.value) AS abs_error, (f.value - t.value) ** 2 AS sq_error, f.raw_key
    FROM candidate f
    JOIN target t ON t.city_key = f.city_key AND t.obs_date = f.target_date AND t.period = f.period
     AND t.variable_key = CASE f.variable_key WHEN 'precip_prob' THEN 'precip_event' ELSE f.variable_key END
    ORDER BY f.source_key, f.variable_key, f.period, f.city_key, f.target_date, f.lead_days;

CREATE TABLE dim_date AS
    SELECT DISTINCT target_date AS date_key, year(target_date)::INT AS year, month(target_date)::INT AS month,
           CASE WHEN month(target_date) IN (12, 1, 2) THEN 'Winter' WHEN month(target_date) <= 5 THEN 'Spring'
                WHEN month(target_date) <= 8 THEN 'Summer' ELSE 'Fall' END AS season
    FROM fact_verification ORDER BY date_key;
CREATE TABLE dim_lead AS
    SELECT lead::INT AS lead_days, CASE WHEN lead <= 2 THEN '1-2 days' WHEN lead <= 4 THEN '3-4 days' ELSE '5-7 days' END AS lead_band
    FROM range(1, 8) AS l(lead) ORDER BY lead;

-- Additive measures at every combination of city, days ahead, month and year. Read exactly one grouping_id at a time
CREATE TABLE agg_cube AS
    SELECT f.source_key, f.variable_key, f.period, f.city_key, f.lead_days, d.month, d.year,
           GROUPING(f.city_key, f.lead_days, d.month, d.year)::INT AS grouping_id,
           count(*) AS n, sum(f.error) AS sum_error, sum(f.abs_error) AS sum_abs_error, sum(f.sq_error) AS sum_sq_error
    FROM fact_verification f JOIN dim_date d ON d.date_key = f.target_date
    GROUP BY f.source_key, f.variable_key, f.period, CUBE (f.city_key, f.lead_days, d.month, d.year)
    ORDER BY ALL;
"""

# Each query lists rows that must not exist
CHECKS = {
    "One row per source, city, variable, date, period and lead":
        "SELECT 1 FROM fact_verification GROUP BY source_key, city_key, variable_key, target_date, period, lead_days HAVING count(*) > 1",
    "Every key exists in its dimension":
        """SELECT 1 FROM fact_verification f
           WHERE NOT EXISTS (FROM dim_source d WHERE d.source_key = f.source_key) OR NOT EXISTS (FROM dim_city d WHERE d.city_key = f.city_key)
              OR NOT EXISTS (FROM dim_variable d WHERE d.variable_key = f.variable_key) OR f.lead_days NOT BETWEEN 1 AND 7""",
    "Temperatures between -40 and 120":
        "SELECT 1 FROM fact_verification WHERE variable_key LIKE 'temp%' AND (forecast_value NOT BETWEEN -40 AND 120 OR observed_value NOT BETWEEN -40 AND 120)",
    "Probabilities and events between 0 and 1":
        "SELECT 1 FROM fact_verification WHERE variable_key LIKE 'precip%' AND (forecast_value NOT BETWEEN 0 AND 1 OR observed_value NOT IN (0, 1))",
    "Highs are not below lows":
        """SELECT 1 FROM fact_verification a JOIN fact_verification b USING (source_key, city_key, target_date, lead_days)
           WHERE a.period = 'daily' AND b.period = 'daily' AND a.variable_key = 'temp_max' AND b.variable_key = 'temp_min'
             AND (a.forecast_value < b.forecast_value OR a.observed_value < b.observed_value)""",
    "No missing values": "SELECT 1 FROM fact_verification WHERE forecast_value IS NULL OR observed_value IS NULL OR raw_key IS NULL",
    "Forecasts were issued before the day they describe": "SELECT 1 FROM fact_verification WHERE issued_at_utc >= target_date",
    "Every source covers every city and lead":  # the official series starts empty and fills up by itself
        """SELECT 1 FROM dim_source s, dim_city c, dim_lead l WHERE s.source_key <> 'nws_official' AND NOT EXISTS
           (FROM fact_verification f WHERE f.source_key = s.source_key AND f.city_key = c.city_key AND f.lead_days = l.lead_days)""",
}
SHRINK = "No source lost more than 1% of its rows"


def build(db, cities):
    db.execute("CREATE TABLE dim_city (city_key TEXT, city_name TEXT, station_id TEXT, time_zone TEXT, region TEXT)")
    db.execute("CREATE TABLE dim_source (source_key TEXT, source_name TEXT, kind TEXT, attribution TEXT)")
    db.execute("CREATE TABLE dim_variable (variable_key TEXT, unit TEXT, metric_family TEXT)")
    load(db, "dim_city", [tuple(c[k] for k in ("city_key", "city_name", "station_id", "time_zone", "region")) for c in cities])
    load(db, "dim_source", SOURCES)
    load(db, "dim_variable", VARIABLES)
    db.execute(FACT_SQL)


def source_facts(db):
    rows = db.execute("SELECT source_key, count(*), min(target_date)::TEXT, max(target_date)::TEXT FROM fact_verification GROUP BY 1 ORDER BY 1").fetchall()
    return {s: {"rows": n, "first_date": a, "last_date": b} for s, n, a, b in rows}


def failed_checks(db, previous=None):
    failed = [name for name, sql in CHECKS.items() if db.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]]
    now = source_facts(db)
    if any(now.get(s, {"rows": 0})["rows"] < 0.99 * old["rows"] for s, old in ((previous or {}).get("sources") or {}).items()):
        failed.append(SHRINK)
    return failed


def as_dicts(query):
    names = [d[0] for d in query.description]
    return [{k: round(v, 3) if isinstance(v, float) else v for k, v in zip(names, r)} for r in query.fetchall()]


def accuracy_summary(db):
    """What the fixed charts read: highs by day and lows by night. Every source is scored on the same city, date and lead.

    The official forecast has its own file until its history is long enough. A source that has ended drops out here by itself.
    """
    return as_dicts(db.execute(f"""
        WITH recent AS (
            SELECT source_key, variable_key, period, max(target_date) AS last FROM fact_verification
            WHERE source_key <> 'nws_official' AND variable_key LIKE 'temp%' AND period <> 'daily' GROUP BY ALL),
        compared AS (SELECT * FROM recent QUALIFY last >= max(last) OVER (PARTITION BY variable_key, period) - {ENDED_DAYS}),
        wanted AS (SELECT variable_key, period, count(*) AS sources FROM compared GROUP BY ALL),
        matched AS (
            SELECT f.* FROM fact_verification f SEMI JOIN compared USING (source_key, variable_key, period) JOIN wanted USING (variable_key, period)
            QUALIFY count(*) OVER (PARTITION BY city_key, variable_key, target_date, period, lead_days) = sources)
        SELECT city_key, variable_key, source_key, lead_days, count(*) AS n, sum(error) AS sum_error,
               sum(abs_error) AS sum_abs_error, sum(sq_error) AS sum_sq_error,
               min(target_date)::TEXT AS first_date, max(target_date)::TEXT AS last_date
        FROM matched GROUP BY ALL ORDER BY ALL"""))


def track_records(db):
    """How far off the official forecast has been, for the Now page. Nothing but official rows may enter."""
    return as_dicts(db.execute("""
        SELECT city_key, variable_key, lead_days, count(*) AS n, sum(abs_error) AS sum_abs_error FROM fact_verification
        WHERE source_key = 'nws_official' AND variable_key LIKE 'temp%' GROUP BY ALL ORDER BY ALL"""))


def chart_data(db):
    """The other fixed charts. Each source joins by itself once it has enough history."""
    return {
        # grouping_id 5 is city by month, over every lead and year. A lean by season needs all twelve months
        "bias": as_dicts(db.execute("""
            SELECT city_key, variable_key, source_key, month, n, sum_error FROM agg_cube SEMI JOIN dim_source s ON s.source_key = agg_cube.source_key AND s.kind <> 'baseline'
            WHERE grouping_id = 5 AND variable_key LIKE 'temp%' AND period <> 'daily'
            QUALIFY count(*) OVER (PARTITION BY city_key, variable_key, source_key) = 12 ORDER BY ALL""")),
        # Rain chances to the nearest 10%, against how often it rained
        "rain": as_dicts(db.execute("""
            SELECT city_key, source_key, lead_days, round(forecast_value * 10)::INT * 10 AS chance, count(*) AS n, sum(forecast_value) AS sum_forecast,
                   sum(observed_value) AS sum_observed, min(target_date)::TEXT AS first_date, max(target_date)::TEXT AS last_date
            FROM fact_verification SEMI JOIN dim_source s ON s.source_key = fact_verification.source_key AND s.kind <> 'baseline'
            WHERE variable_key = 'precip_prob' AND period <> 'daily' GROUP BY ALL ORDER BY ALL""")),
        # Humans against models, only where all three forecast the same thing
        "official": as_dicts(db.execute("""
            WITH matched AS (
                SELECT * FROM fact_verification WHERE source_key IN ('nws_official', 'nws_mos', 'openmeteo_gfs') AND variable_key LIKE 'temp%' AND period <> 'daily'
                QUALIFY count(*) OVER (PARTITION BY city_key, variable_key, target_date, period, lead_days) = 3)
            SELECT city_key, variable_key, source_key, lead_days, count(*) AS n, sum(error) AS sum_error, sum(abs_error) AS sum_abs_error, sum(sq_error) AS sum_sq_error,
                   min(target_date)::TEXT AS first_date, max(target_date)::TEXT AS last_date
            FROM matched GROUP BY ALL ORDER BY ALL""")),
    }


SHOWN = {("temp_max", "day"): "high", ("temp_min", "night"): "low", ("precip_prob", "day"): "rain", ("precip_event", "day"): "rain"}


def forecast_days(db, city):
    """(year, what each source said about every day of it and what happened). Lists run day by day, forecasts seven to a day, 1 to 7 days ahead."""
    first, last = db.execute("SELECT min(obs_date), max(obs_date) FROM target WHERE city_key = ? AND period <> 'daily'", [city]).fetchone()
    for year in range(first.year, last.year + 1) if first else ():
        start, end = max(first, date(year, 1, 1)), min(last, date(year, 12, 31))
        size, out = (end - start).days + 1, {"start": start.isoformat(), "actual": {}, "normal": {}, "sources": {}}
        span = [city, start, end]

        def put(into, variable, period, at, value, length):
            if name := SHOWN.get((variable, period)):
                into.setdefault(name, [None] * length)[at] = round(value, 2 if name == "rain" else 1)
        for table, key in (("target", "actual"), ("normal", "normal")):
            for variable, period, day, value in db.execute(f"SELECT variable_key, period, obs_date, value FROM {table} WHERE city_key = ? AND obs_date BETWEEN ? AND ?", span).fetchall():
                put(out[key], variable, period, (day - start).days, value, size)
        for source, variable, period, day, lead, value in db.execute("""
                SELECT source_key, variable_key, period, target_date, lead_days, value FROM candidate
                WHERE source_key NOT IN ('persistence', 'climatology') AND value IS NOT NULL AND lead_days BETWEEN 1 AND 7
                  AND city_key = ? AND target_date BETWEEN ? AND ? ORDER BY ALL""", span).fetchall():
            put(out["sources"].setdefault(source, {}), variable, period, (day - start).days * 7 + lead - 1, value, size * 7)
        yield year, out


def biggest_misses(db):
    """The five worst days for each city and source, one entry a day."""
    return as_dicts(db.execute("""
        WITH worst AS (
            SELECT f.* FROM fact_verification f SEMI JOIN dim_source s ON s.source_key = f.source_key AND s.kind <> 'baseline'
            WHERE variable_key LIKE 'temp%' AND period <> 'daily'
            QUALIFY row_number() OVER (PARTITION BY source_key, city_key, target_date ORDER BY abs_error DESC, lead_days, variable_key) = 1)
        SELECT city_key, source_key, variable_key, target_date::TEXT AS date, lead_days, forecast_value, observed_value
        FROM worst QUALIFY row_number() OVER (PARTITION BY source_key, city_key ORDER BY abs_error DESC, target_date DESC) <= 5
        ORDER BY city_key, source_key, abs_error DESC, target_date DESC"""))


# Fact rows for the Explore page, small enough for a browser: only what the charts score, and nothing it can work out itself.
# `common` marks the cases every forecaster covered (the two that give a chance of rain, all three for temperatures)
EXPLORE_SQL = """
    SELECT source_key, city_key, variable_key, period, target_date, lead_days::TINYINT AS lead_days, forecast_value::FLOAT AS forecast, observed_value::FLOAT AS actual,
           count(*) FILTER (kind <> 'baseline') OVER (PARTITION BY city_key, variable_key, period, target_date, lead_days)
               = CASE variable_key WHEN 'precip_prob' THEN 2 ELSE 3 END AS common
    FROM fact_verification JOIN dim_source USING (source_key)
    WHERE period <> 'daily' AND variable_key <> 'precip_event'
    ORDER BY variable_key, period, city_key, target_date, source_key, lead_days"""


def observed_history(db, city):
    """Every day since 1991, gaps included, as plain lists a browser can read without a database."""
    rows = db.execute("""
        WITH o AS (SELECT obs_date, any_value(value) FILTER (variable_key = 'temp_max') AS high, any_value(value) FILTER (variable_key = 'temp_min') AS low,
                          any_value(value) FILTER (variable_key = 'precip') AS rain, any_value(value) FILTER (variable_key = 'snow') AS snow
                   FROM observation WHERE city_key = $1 AND period = 'daily' GROUP BY 1)
        SELECT d.day::DATE::TEXT, high, low, rain, snow
        FROM (SELECT unnest(generate_series(min(obs_date), max(obs_date), INTERVAL 1 DAY)) AS day FROM o) d
        LEFT JOIN o ON o.obs_date = d.day::DATE ORDER BY 1""", [city]).fetchall()
    _, high, low, rain, snow = zip(*rows)
    whole = [[None if v is None else round(v) for v in s] for s in (high, low)]
    return {"start": rows[0][0], "high": whole[0], "low": whole[1], "rain": rain, "snow": snow}


def publish(db, root, now):
    """Versioned files first, manifest last, so a reader never sees half an update."""
    version = now.strftime("%Y%m%dT%H%M%SZ")
    folder = Path(root) / "marts/v1" / version
    folder.mkdir(parents=True, exist_ok=True)
    for table in ("fact_verification", "dim_city", "dim_date", "dim_source", "dim_variable", "dim_lead", "agg_cube"):
        db.execute(f"COPY {table} TO '{(folder / table).as_posix()}.parquet' (FORMAT PARQUET, COMPRESSION ZSTD)")
    db.execute(f"COPY ({EXPLORE_SQL}) TO '{(folder / 'explore.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 12)")

    def save(name, value):
        (folder / name).write_text(json.dumps(value, separators=(",", ":")), encoding="utf-8")
    save("accuracy.json", accuracy_summary(db))
    save("track.json", track_records(db))
    save("charts.json", chart_data(db))
    save("misses.json", biggest_misses(db))
    for (city,) in db.execute("SELECT city_key FROM dim_city").fetchall():
        save(f"observed_{city}.json", observed_history(db, city))
        for year, days in forecast_days(db, city):
            save(f"days_{city}_{year}.json", days)
    manifest = {
        "version": version, "built_at": now.isoformat(timespec="seconds"),
        "files": {p.name: f"/marts/v1/{version}/{p.name}" for p in sorted(folder.iterdir())},
        "sources": source_facts(db),
        "checks": {name: "passed" for name in [*CHECKS, SHRINK]},
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def run(root, cities, now=None, rebuild=False):
    """Returns (curated files changed, manifest). On any failure nothing is published and the last good version stays."""
    now, root = now or datetime.now(timezone.utc), Path(root)
    state_path, manifest_path = root / STATE_KEY, root / "marts/v1/manifest.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"runs": {}}
    previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    entry, changed, manifest = {"at": now.isoformat(timespec="seconds"), "ok": False}, [], None
    reader = None
    try:
        if rebuild:
            shutil.rmtree(root / "curated", ignore_errors=True)
        elif not state.get("last_good"):
            raise RuntimeError("no earlier run to update: rebuild first")
        since = None if rebuild else datetime.fromisoformat(state["last_good"]).date() - timedelta(days=LOOK_BACK)
        reader = Reader(root / "raw", cities, now, since)
        db = duckdb.connect()
        if os.environ.get("DUCKDB_MEMORY"):  # in Lambda: spill to disk rather than run out
            db.execute(f"SET memory_limit = '{os.environ['DUCKDB_MEMORY']}'; SET temp_directory = '{Path(tempfile.gettempdir()).as_posix()}/duckdb'")
        changed = curate(db, root, reader)
        build(db, cities)
        failed = failed_checks(db, None if rebuild else previous)
        if failed:
            entry["failed_checks"] = failed
            raise RuntimeError("Failed checks: " + "; ".join(failed))
        manifest = publish(db, root, now)
        state["last_good"], entry["ok"] = entry["at"], True
    except Exception as e:
        entry["error"] = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        entry["set_aside"] = reader.quarantined[:20] if reader else []
        state["runs"][now.date().isoformat()] = entry
        state["runs"] = dict(sorted(state["runs"].items())[-400:])
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state), encoding="utf-8")
        print(json.dumps(entry))
    return changed, manifest


if __name__ == "__main__":
    import yaml
    config = Path(__file__).resolve().parent.parent / "config/locations.yml"
    run(sys.argv[2], yaml.safe_load(config.read_text(encoding="utf-8"))["cities"], rebuild=sys.argv[1] == "rebuild")
