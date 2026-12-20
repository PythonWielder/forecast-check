"""Recompute random fact rows straight from raw files. Shares no code with the transform, on purpose.

    python scripts/independent_check.py data/raw data/out [seed]
"""
import gzip
import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb  # only to read the published Parquet file
import yaml

raw, out = Path(sys.argv[1]), Path(sys.argv[2])
seed = int(sys.argv[3]) if len(sys.argv) > 3 else random.randrange(10**6)
offset = {c["city_key"]: c["standard_offset_hours"] for c in yaml.safe_load(open("config/locations.yml", encoding="utf-8"))["cities"]}
manifest = json.loads((out / "marts/v1/manifest.json").read_text())
fact = str(out / manifest["files"]["fact_verification.parquet"].lstrip("/"))


def bodies(source):
    for path in raw.rglob("*.json.gz"):
        if f"source={source}" in path.as_posix():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                record = json.load(f)
            yield record["meta"]["city_key"], json.loads(record["body"])


seen = {}
for city, body in bodies("ghcn_daily"):
    for r in body:
        for name, field in (("temp_max", "TMAX"), ("temp_min", "TMIN"), ("rain", "PRCP")):
            flags = r.get(field + "_ATTRIBUTES", ",,").split(",")
            if r.get(field, "").strip() and not (len(flags) > 1 and flags[1].strip()):
                v = float(r[field])
                seen[city, name, date.fromisoformat(r["DATE"])] = (1.0 if v >= 0.01 else 0.0) if name == "rain" else v

model = {}
for city, body in bodies("openmeteo_gfs"):
    for column, values in body["hourly"].items():
        if column != "time":
            for t, v in zip(body["hourly"]["time"], values):
                if v is not None:
                    model[city, column, t] = v


def recompute(source, city, variable, day, lead):
    name = "rain" if variable.startswith("precip") else variable
    truth = seen[city, name, day]
    if source == "persistence":
        return seen[city, name, day - timedelta(days=lead + 1)], truth
    if source == "climatology":
        values = []
        for y in range(1991, day.year):
            try:
                middle = day.replace(year=y)
            except ValueError:
                middle = date(y, 2, 28)
            values += [seen[city, name, d] for k in range(-7, 8) if (d := middle + timedelta(days=k)).year < day.year and (city, name, d) in seen]
        return sum(values) / len(values), truth
    # Local standard midnight, written as UTC
    start = datetime(day.year, day.month, day.day) - timedelta(hours=offset[city])
    if name == "rain":
        total = sum(model[city, f"precipitation_previous_day{lead}", (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")] for h in range(1, 25))
        return (1.0 if round(total, 3) >= 0.01 else 0.0), truth
    temps = [model[city, f"temperature_2m_previous_day{lead}", (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")] for h in range(24)]
    return (max if variable == "temp_max" else min)(temps), truth


db = duckdb.connect()
rows = db.execute(f"SELECT source_key, city_key, variable_key, target_date, lead_days, forecast_value, observed_value, error, abs_error, sq_error FROM '{fact}' ORDER BY ALL").fetchall()
bad = 0
for r in random.Random(seed).sample(rows, 200):
    f, o = recompute(*r[:5])
    if any(abs(a - b) > 1e-6 for a, b in zip((f, o, f - o, abs(f - o), (f - o) ** 2), r[5:])):
        bad += 1
        print("MISMATCH", r, "expected", f, o)
print(f"seed {seed}: {200 - bad} of 200 random rows match")

for variable in ("temp_max", "temp_min"):
    mae = {s: [m for (m,) in db.execute(f"SELECT avg(abs_error) FROM '{fact}' WHERE variable_key = ? AND source_key = ? GROUP BY lead_days ORDER BY lead_days", [variable, s]).fetchall()]
           for s in ("openmeteo_gfs", "climatology", "persistence")}
    for s, m in mae.items():
        print(variable, s.ljust(14), " ".join(f"{x:5.2f}" for x in m))
    if not mae["openmeteo_gfs"][0] < mae["openmeteo_gfs"][3] < mae["openmeteo_gfs"][6]:
        bad += 1
        print("IMPLAUSIBLE: error does not grow with days ahead")
    if mae["openmeteo_gfs"][0] >= mae["climatology"][0]:
        bad += 1
        print("IMPLAUSIBLE: one-day forecast loses to the long-term normal")
sys.exit(bool(bad))
