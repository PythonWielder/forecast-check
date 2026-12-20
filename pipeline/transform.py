"""Rebuild every result from raw files. The same raw files always give the same answer.

    python -m pipeline.transform data/raw data/out
"""
import gzip
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parent.parent
LEADS = range(1, 8)

SOURCES = [
    ("openmeteo_gfs", "GFS model", "model", "Open-Meteo.com (CC BY 4.0), from NOAA GFS"),
    ("persistence", "Repeat the last day", "baseline", "Computed from NOAA daily records"),
    ("climatology", "Long-term normal", "baseline", "Computed from NOAA daily records since 1991"),
]
VARIABLES = [
    ("temp_max", "degF", "continuous"),
    ("temp_min", "degF", "continuous"),
    ("precip_event", "0 or 1", "event"),
    ("precip_prob", "0 to 1", "probability"),
]


def read_raw(folder, source):
    """Yield (meta, parsed body, raw key), oldest download first so later ones win."""
    found = []
    for path in sorted(Path(folder).glob(f"source={source}/**/*.json.gz")):
        record = json.loads(gzip.decompress(path.read_bytes()))
        found.append((record["meta"], record["body"], "raw/" + path.relative_to(folder).as_posix()))
    found.sort(key=lambda f: (f[0]["fetched_at"], f[2]))
    for meta, body, key in found:
        yield meta, json.loads(body), key


def number(text):
    text = (text or "").strip()
    return float(text) if text else None


def observation_rows(folder):
    """NOAA daily records run midnight to midnight local standard time. Values that failed NOAA's checks are dropped."""
    snow = {}
    for meta, body, _ in read_raw(folder, "ghcn_snow"):
        for r in body:
            flags = ((r.get("SNOW_ATTRIBUTES") or "") + ",,").split(",")
            snow[meta["city_key"], r["DATE"]] = None if flags[1].strip() else number(r.get("SNOW"))
    best = {}
    for meta, body, key in read_raw(folder, "ghcn_daily"):
        for r in body:
            values = []
            for field in ("TMAX", "TMIN", "PRCP"):
                flags = ((r.get(field + "_ATTRIBUTES") or "") + ",,").split(",")
                values.append(None if flags[1].strip() else number(r.get(field)))
            best[meta["city_key"], r["DATE"]] = (meta["city_key"], r["DATE"], *values, key, snow.get((meta["city_key"], r["DATE"])))
    return list(best.values())


def openmeteo_rows(folder, offsets):
    """Hourly UTC values to daily ones, over the same local standard day NOAA uses. Only complete days count."""
    best = {}
    for meta, body, key in read_raw(folder, "openmeteo_gfs"):
        city, hourly = meta["city_key"], body["hourly"]
        shift = timedelta(hours=offsets[city])
        times = [datetime.fromisoformat(t) + shift for t in hourly["time"]]
        for lead in LEADS:
            days = {}
            for local, temp, rain in zip(times, hourly[f"temperature_2m_previous_day{lead}"], hourly[f"precipitation_previous_day{lead}"]):
                if temp is not None:
                    days.setdefault(local.date(), ([], []))[0].append(temp)
                # Rain is the total for the hour before the timestamp, so midnight belongs to the day before
                if rain is not None:
                    days.setdefault((local - timedelta(hours=1)).date(), ([], []))[1].append(rain)
            for day, (temps, rains) in days.items():
                # A file boundary splits a local day in two, so collect the parts before judging completeness
                old = best.get((city, day, lead), {"files": {}})
                old["files"][body["hourly"]["time"][0][:7]] = (temps, rains, key)
                best[city, day, lead] = old
    rows = []
    for (city, day, lead), parts in best.items():
        files = [parts["files"][k] for k in sorted(parts["files"])]
        temps, rains = [t for f in files for t in f[0]], [r for f in files for r in f[1]]
        key = files[-1][2]
        if len(temps) == 24:
            rows.append((city, day, lead, "temp_max", max(temps), key))
            rows.append((city, day, lead, "temp_min", min(temps), key))
        if len(rains) == 24:
            rows.append((city, day, lead, "precip_event", float(round(sum(rains), 3) >= 0.01), key))
    return rows


FACT_SQL = """
CREATE TABLE observed AS
    SELECT city_key, obs_date, 'temp_max' AS variable_key, tmax AS value, raw_key FROM observation WHERE tmax IS NOT NULL
    UNION ALL SELECT city_key, obs_date, 'temp_min', tmin, raw_key FROM observation WHERE tmin IS NOT NULL
    UNION ALL SELECT city_key, obs_date, 'precip_event', (prcp >= 0.01)::DOUBLE, raw_key FROM observation WHERE prcp IS NOT NULL;

CREATE TABLE target AS
    SELECT * FROM observed WHERE obs_date >= (SELECT min(target_date) FROM openmeteo);

-- Normal for a date: the 15 days centered on it, in earlier years only.
-- Records start in 1991, so a window centered in 1990 would add a stray day or two of January 1991
CREATE TABLE normal AS
    SELECT t.city_key, t.obs_date, t.variable_key, avg(o.value) AS value
    FROM target t
    CROSS JOIN range(1, 46) AS back(years)
    JOIN observed o
      ON o.city_key = t.city_key AND o.variable_key = t.variable_key
     AND o.obs_date BETWEEN (t.obs_date - to_years(back.years::INT))::DATE - 7 AND (t.obs_date - to_years(back.years::INT))::DATE + 7
     AND year(o.obs_date) < year(t.obs_date)
     AND year(t.obs_date) - back.years >= 1991
    GROUP BY ALL
    HAVING count(DISTINCT back.years) >= 10;

CREATE TABLE forecast AS
    SELECT 'openmeteo_gfs' AS source_key, city_key, target_date, lead_days, variable_key, value,
           'fixed_offset' AS lead_method, 'backfill' AS ingest_method, raw_key
    FROM openmeteo
    UNION ALL
    -- The issue day is not over when the forecast is made, so the latest complete day is the one before it
    SELECT 'persistence', t.city_key, t.obs_date, l.lead, t.variable_key, o.value, 'issue_date', 'computed', o.raw_key
    FROM target t CROSS JOIN range(1, 8) AS l(lead)
    JOIN observed o ON o.city_key = t.city_key AND o.variable_key = t.variable_key AND o.obs_date = t.obs_date - l.lead::INT - 1
    UNION ALL
    SELECT 'climatology', n.city_key, n.obs_date, l.lead,
           CASE n.variable_key WHEN 'precip_event' THEN 'precip_prob' ELSE n.variable_key END, n.value, 'issue_date', 'computed', t.raw_key
    FROM normal n JOIN target t USING (city_key, obs_date, variable_key) CROSS JOIN range(1, 8) AS l(lead);

CREATE TABLE fact_verification AS
    SELECT f.source_key, f.city_key, f.variable_key, f.target_date, f.lead_days::INT AS lead_days, 'daily' AS period,
           NULL::TIMESTAMP AS issued_at_utc, f.lead_method, f.ingest_method,
           f.value AS forecast_value, t.value AS observed_value,
           f.value - t.value AS error, abs(f.value - t.value) AS abs_error, (f.value - t.value) ** 2 AS sq_error, f.raw_key
    FROM forecast f
    JOIN target t ON t.city_key = f.city_key AND t.obs_date = f.target_date
     AND t.variable_key = CASE f.variable_key WHEN 'precip_prob' THEN 'precip_event' ELSE f.variable_key END
    ORDER BY f.source_key, f.variable_key, f.city_key, f.target_date, f.lead_days;

CREATE TABLE dim_date AS
    SELECT DISTINCT target_date AS date_key, year(target_date)::INT AS year, month(target_date)::INT AS month,
           CASE WHEN month(target_date) IN (12, 1, 2) THEN 'Winter' WHEN month(target_date) <= 5 THEN 'Spring'
                WHEN month(target_date) <= 8 THEN 'Summer' ELSE 'Fall' END AS season
    FROM fact_verification ORDER BY date_key;
CREATE TABLE dim_lead AS
    SELECT lead::INT AS lead_days, CASE WHEN lead <= 2 THEN '1-2 days' WHEN lead <= 4 THEN '3-4 days' ELSE '5-7 days' END AS lead_band
    FROM range(1, 8) AS l(lead) ORDER BY lead;
"""

# Each query lists rows that must not exist
CHECKS = {
    "one row per source, city, variable, date, period and lead":
        "SELECT 1 FROM fact_verification GROUP BY source_key, city_key, variable_key, target_date, period, lead_days HAVING count(*) > 1",
    "every key exists in its dimension":
        """SELECT 1 FROM fact_verification f
           WHERE NOT EXISTS (FROM dim_source d WHERE d.source_key = f.source_key) OR NOT EXISTS (FROM dim_city d WHERE d.city_key = f.city_key)
              OR NOT EXISTS (FROM dim_variable d WHERE d.variable_key = f.variable_key) OR f.lead_days NOT BETWEEN 1 AND 7""",
    "temperatures between -40 and 120":
        "SELECT 1 FROM fact_verification WHERE variable_key LIKE 'temp%' AND (forecast_value NOT BETWEEN -40 AND 120 OR observed_value NOT BETWEEN -40 AND 120)",
    "probabilities and events between 0 and 1":
        "SELECT 1 FROM fact_verification WHERE variable_key LIKE 'precip%' AND (forecast_value NOT BETWEEN 0 AND 1 OR observed_value NOT IN (0, 1))",
    "highs are not below lows":
        """SELECT 1 FROM fact_verification a JOIN fact_verification b USING (source_key, city_key, target_date, lead_days)
           WHERE a.variable_key = 'temp_max' AND b.variable_key = 'temp_min' AND (a.forecast_value < b.forecast_value OR a.observed_value < b.observed_value)""",
    "no missing values": "SELECT 1 FROM fact_verification WHERE forecast_value IS NULL OR observed_value IS NULL OR raw_key IS NULL",
    "every source covers every city and lead":
        """SELECT 1 FROM dim_source s, dim_city c, dim_lead l WHERE NOT EXISTS
           (FROM fact_verification f WHERE f.source_key = s.source_key AND f.city_key = c.city_key AND f.lead_days = l.lead_days)""",
}


def build(raw, cities):
    db = duckdb.connect()
    db.execute("CREATE TABLE observation (city_key TEXT, obs_date DATE, tmax DOUBLE, tmin DOUBLE, prcp DOUBLE, raw_key TEXT, snow DOUBLE)")
    db.execute("CREATE TABLE openmeteo (city_key TEXT, target_date DATE, lead_days INT, variable_key TEXT, value DOUBLE, raw_key TEXT)")
    db.execute("CREATE TABLE dim_city (city_key TEXT, city_name TEXT, station_id TEXT, time_zone TEXT, region TEXT)")
    db.execute("CREATE TABLE dim_source (source_key TEXT, source_name TEXT, kind TEXT, attribution TEXT)")
    db.execute("CREATE TABLE dim_variable (variable_key TEXT, unit TEXT, metric_family TEXT)")
    load(db, "observation", observation_rows(raw))
    load(db, "openmeteo", openmeteo_rows(raw, {c["city_key"]: c["standard_offset_hours"] for c in cities}))
    load(db, "dim_city", [tuple(c[k] for k in ("city_key", "city_name", "station_id", "time_zone", "region")) for c in cities])
    load(db, "dim_source", SOURCES)
    load(db, "dim_variable", VARIABLES)
    db.execute(FACT_SQL)
    return db


def load(db, table, rows):
    """Bulk insert by column; executemany is far too slow for this many rows."""
    if rows:
        names = [d[0] for d in db.execute(f"SELECT * FROM {table} LIMIT 0").description]
        columns = [[str(v) if isinstance(v, date) else v for v in column] for column in zip(*rows)]
        picks = ", ".join(f"unnest(${i + 1}) AS {n}" for i, n in enumerate(names))
        db.execute(f"INSERT INTO {table} SELECT {picks}", columns)


def failed_checks(db):
    return [name for name, sql in CHECKS.items() if db.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]]


def accuracy_summary(db):
    """What the fixed charts read. Every source is scored on the same city, date and lead."""
    rows = db.execute("""
        WITH sources AS (SELECT variable_key, count(DISTINCT source_key) AS wanted FROM fact_verification GROUP BY 1),
        matched AS (
            SELECT f.* FROM fact_verification f JOIN sources USING (variable_key)
            QUALIFY count(*) OVER (PARTITION BY city_key, variable_key, target_date, period, lead_days) = wanted)
        SELECT city_key, variable_key, source_key, lead_days, count(*) AS n, sum(error) AS sum_error,
               sum(abs_error) AS sum_abs_error, sum(sq_error) AS sum_sq_error,
               min(target_date)::TEXT AS first_date, max(target_date)::TEXT AS last_date
        FROM matched WHERE variable_key LIKE 'temp%' GROUP BY ALL ORDER BY ALL""")
    names = [d[0] for d in rows.description]
    return [{k: round(v, 3) if isinstance(v, float) else v for k, v in zip(names, r)} for r in rows.fetchall()]


def observed_history(db, city):
    """Every day since 1991, gaps included, as plain lists a browser can read without a database."""
    rows = db.execute("""
        SELECT d.day::DATE::TEXT, o.tmax, o.tmin, o.prcp, o.snow
        FROM (SELECT unnest(generate_series(min(obs_date), max(obs_date), INTERVAL 1 DAY)) AS day FROM observation WHERE city_key = $1) d
        LEFT JOIN observation o ON o.city_key = $1 AND o.obs_date = d.day::DATE ORDER BY 1""", [city]).fetchall()
    _, high, low, rain, snow = zip(*rows)
    whole = [[None if v is None else round(v) for v in s] for s in (high, low)]
    return {"start": rows[0][0], "high": whole[0], "low": whole[1], "rain": rain, "snow": snow}


def publish(db, out, now):
    """Versioned files first, manifest last, so a reader never sees half an update."""
    version = now.strftime("%Y%m%dT%H%M%SZ")
    folder = Path(out) / "marts/v1" / version
    folder.mkdir(parents=True, exist_ok=True)
    for table in ("fact_verification", "dim_city", "dim_date", "dim_source", "dim_variable", "dim_lead"):
        db.execute(f"COPY {table} TO '{(folder / table).as_posix()}.parquet' (FORMAT PARQUET, COMPRESSION ZSTD)")
    (folder / "accuracy.json").write_text(json.dumps(accuracy_summary(db), separators=(",", ":")), encoding="utf-8")
    for (city,) in db.execute("SELECT city_key FROM dim_city").fetchall():
        (folder / f"observed_{city}.json").write_text(json.dumps(observed_history(db, city), separators=(",", ":")), encoding="utf-8")
    sources = db.execute("SELECT source_key, count(*), min(target_date)::TEXT, max(target_date)::TEXT FROM fact_verification GROUP BY 1 ORDER BY 1").fetchall()
    manifest = {
        "version": version, "built_at": now.isoformat(timespec="seconds"),
        "files": {p.name: f"/marts/v1/{version}/{p.name}" for p in sorted(folder.iterdir())},
        "sources": {s: {"rows": n, "first_date": a, "last_date": b} for s, n, a, b in sources},
        "checks": {name: "passed" for name in CHECKS},
    }
    (folder.parent / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def main(raw, out):
    cities = yaml.safe_load((ROOT / "config/locations.yml").read_text(encoding="utf-8"))["cities"]
    db = build(raw, cities)
    failed = failed_checks(db)
    if failed:
        raise SystemExit("Nothing published. Failed checks: " + "; ".join(failed))
    print(json.dumps(publish(db, out, datetime.now(timezone.utc)), indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
