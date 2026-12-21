"""Recompute random fact rows straight from raw files. Shares no code with the pipeline, on purpose.

    python scripts/independent_check.py data [seed]
"""
import gzip
import json
import random
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb  # only to read the published Parquet file
import yaml

root = Path(sys.argv[1])
seed = int(sys.argv[2]) if len(sys.argv) > 2 else random.randrange(10**6)
offset = {c["city_key"]: c["standard_offset_hours"] for c in yaml.safe_load(open("config/locations.yml", encoding="utf-8"))["cities"]}
manifest = json.loads((root / "marts/v1/manifest.json").read_text())
fact = str(root / manifest["files"]["fact_verification.parquet"].lstrip("/"))
H = timedelta(hours=1)


def bodies(source):
    """Oldest download first, so a later copy of the same value overwrites the earlier one."""
    records = []
    for path in root.joinpath("raw").rglob("*.json.gz"):
        if f"source={source}/" in path.as_posix():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                records.append((json.load(f), path))
    for record, path in sorted(records, key=lambda r: (r[0]["meta"]["fetched_at"], r[1].as_posix())):
        yield record["meta"], record["body"]


def local(day, hour, city):
    """An hour of the local standard day, in UTC."""
    return datetime(day.year, day.month, day.day) + timedelta(hours=hour - offset[city])


# NOAA daily records
noaa = {}
for meta, body in bodies("ghcn_daily"):
    for r in json.loads(body):
        for name, field in (("temp_max", "TMAX"), ("temp_min", "TMIN"), ("rain", "PRCP")):
            flags = r.get(field + "_ATTRIBUTES", ",,").split(",")
            good = r.get(field, "").strip() and not (len(flags) > 1 and flags[1].strip())
            noaa[meta["city_key"], name, date.fromisoformat(r["DATE"])] = float(r[field]) if good else None

# Airport reports, by city and then by clock hour
reports = defaultdict(dict)
for meta, body in bodies("iem_asos"):
    for line in body.splitlines()[1:]:
        _, at, temp, rain, metar = line.split(",", 4)
        reports[meta["city_key"]][at, metar] = (temp, rain)
air = defaultdict(lambda: defaultdict(list))
for city, lines in reports.items():
    for (at, metar), (temp, rain) in lines.items():
        air[city][at[:13]].append((int(at[14:16]), temp, rain, metar))
del reports


def middle(values):
    s = sorted(values)
    return (s[(len(s) - 1) // 2] + s[len(s) // 2]) / 2


# Faulty readings: more than 15 degrees above, or below, both what came in the 3 hours before and in the 3 hours after
faulty = set()
for city, by_hour in air.items():
    line = sorted((datetime.strptime(h, "%Y-%m-%d %H") + timedelta(minutes=m), float(t)) for h, got in by_hour.items() for m, t, _, _ in got
                  if t not in ("M", "") and -60 <= float(t) <= 130)
    for i, (at, v) in enumerate(line):
        if not any(abs(v - line[j][1]) > 15 for j in (i - 1, i + 1) if 0 <= j < len(line)):
            near = [x for x in line[max(0, i - 60):i + 61] if abs(x[0] - at) <= 3 * H]
            if max(abs(v - x[1]) for x in near) <= 15:
                continue
        around = range(max(0, i - 200), min(len(line), i + 201))
        left = [line[j][1] for j in around if j < i and at - line[j][0] <= 3 * H]
        right = [line[j][1] for j in around if j > i and line[j][0] - at <= 3 * H]
        if left and right and ((v > middle(left) + 15 and v > middle(right) + 15) or (v < middle(left) - 15 and v < middle(right) - 15)):
            faulty.add((city, at, v))


def hours(start, count, city):
    for i in range(count):
        yield start + i * H, air[city].get((start + i * H).strftime("%Y-%m-%d %H"), [])


def airport(city, name, period, day):
    """Highs 7 AM to 7 PM and lows 7 PM to 8 AM local standard time; rain 12 to 24 and 0 to 12 UTC."""
    if name == "rain":
        start = datetime(day.year, day.month, day.day, 12 if period == "day" else 0)
        hourly = [[0.0 if r[2] == "T" else float(r[2]) for r in got if r[2] not in ("M", "") and (r[2] == "T" or float(r[2]) <= 5)] for _, got in hours(start, 12, city)]
        total = round(sum(max(h) for h in hourly if h), 2)
        return None if total < 0.01 and not all(hourly) else float(total >= 0.01)
    start, count = (local(day, 7, city), 12) if period == "day" else (local(day, -5, city), 13)
    values, covered, best = [], 0, max if period == "day" else min

    def good(at, got):
        return [float(r[1]) for r in got if r[1] not in ("M", "") and -60 <= float(r[1]) <= 130 and (city, at + timedelta(minutes=r[0]), float(r[1])) not in faulty]
    for at, got in hours(start, count, city):
        temps = good(at, got)
        covered += bool(temps)
        values += temps
        for minute, _, _, metar in got:
            if at.hour in (5, 11, 17, 23) and minute >= 45 and at - 5 * H >= start and " RMK " in metar:
                group = re.findall(r"(?:^| )" + ("1" if period == "day" else "2") + r"([01]\d{3})(?![\d/])", metar.split(" RMK ", 1)[1])
                nearby = [v for a, g in hours(at - 5 * H, 6, city) for v in good(a, g)]
                values += [v for g in group if nearby and abs((v := round(int(g[1:]) / (-10 if g[0] == "1" else 10) * 1.8 + 32)) - best(nearby)) <= 8]
    if covered < count - 1:
        return None
    # NOAA's record has the last word once it is in
    if period == "day":
        limit = noaa.get((city, "temp_max", day))
        return None if limit is not None and best(values) > limit + 2 else best(values)
    lows = [noaa.get((city, "temp_min", d)) for d in (day, day - timedelta(days=1))]
    return None if None not in lows and best(values) < min(lows) - 2 else best(values)


cache = {}


def truth(city, name, period, day):
    key = city, name, period, day
    if key not in cache:
        if period == "daily":
            v = noaa.get((city, name, day))
            cache[key] = float(v >= 0.01) if name == "rain" and v is not None else v
        else:
            cache[key] = airport(city, name, period, day)
    return cache[key]


model = {}
for meta, body in bodies("openmeteo_gfs"):
    hourly = json.loads(body)["hourly"]
    for column, values in hourly.items():
        if column.startswith(("temperature", "precipitation_previous")):
            model.update(((meta["city_key"], column, t), v) for t, v in zip(hourly["time"], values) if v is not None)

mos = {}
for meta, body in bodies("iem_mos"):
    names, *lines = [line.split(",") for line in body.strip().splitlines()]
    for r in lines:
        r = dict(zip(names, r))
        if r["runtime"][11:13] == "00" and r["ftime"][11:13] in ("00", "12"):
            mos[meta["city_key"], meta["product"], r["runtime"][:10], r["ftime"][:13]] = (r["n_x"], r["p12"])

official = defaultdict(list)
for meta, body in bodies("nws_official"):
    if meta["issued_at"]:
        official[meta["city_key"], meta["product"]].append((meta["fetched_at"][:16], body))


noaa_archive = {}
for meta, body in bodies("nws_official"):
    if meta["product"] == "ndfd":
        noaa_archive.update(((meta["city_key"], r["element"], r["day"], r["end"][:13]), r["value"]) for r in json.loads(body))


def archived(city, name, period, day, lead):
    end = f"{day + timedelta(days=1)}T00" if period == "day" else f"{day}T12"
    v = noaa_archive[city, {"rain": "pop12", "temp_max": "maxt", "temp_min": "mint"}[name], str(day - timedelta(days=lead)), end]
    return v / 100 if name == "rain" else float(round((v - 273.15) * 1.8 + 32))


def forecast(source, city, variable, period, day, lead, method):
    name = "rain" if variable.startswith("precip") else variable
    if source == "persistence":
        return truth(city, name, period, day - timedelta(days=lead + 1))
    if source == "climatology":
        values, first = [], date(1991 if period == "daily" else 2010, 1, 1)
        for y in range(first.year, day.year):
            middle = date(y, 2, 28) if (day.month, day.day) == (2, 29) and y % 4 else day.replace(year=y)
            around = [middle + timedelta(days=k) for k in range(-7, 8)]
            values += [truth(city, name, period, d) for d in around if d.year < day.year and d >= first]
        values = [v for v in values if v is not None]
        return sum(values) / len(values)
    if source == "nws_mos":
        ends = datetime(day.year, day.month, day.day) + timedelta(days=1 if period == "day" else 0, hours=0 if period == "day" else 12)
        row = mos[city, "GFS" if lead < 3 else "MEX", (day - timedelta(days=lead)).isoformat(), ends.strftime("%Y-%m-%d %H")]
        return float(row[1]) / 100 if name == "rain" else float(row[0])
    if source == "nws_official" and method == "ndfd":
        return archived(city, name, period, day, lead)
    if source == "nws_official":
        issue = day - timedelta(days=lead)
        body = json.loads(max(x for x in official[city, "forecast" if name == "rain" else "grid"] if x[0] <= f"{issue}T12:30")[1])["properties"]
        if name == "rain":
            end = f"{day}T{'18' if period == 'day' else '06'}"
            return next(p for p in body["periods"] if p["endTime"].startswith(end))["probabilityOfPrecipitation"]["value"] / 100
        start = local(day, 7 if period == "day" else -5, city).isoformat()
        series = body["maxTemperature" if period == "day" else "minTemperature"]["values"]
        return round(next(v["value"] for v in series if v["validTime"].startswith(start)) * 1.8 + 32, 1)
    if name == "rain":
        start, count = (local(day, 0, city), 24) if period == "daily" else (datetime(day.year, day.month, day.day, 12 if period == "day" else 0), 12)
        return float(round(sum(model[city, f"precipitation_previous_day{lead}", f"{start + i * H:%Y-%m-%dT%H:%M}"] for i in range(1, count + 1)), 3) >= 0.01)
    first, last = {"daily": (0, 23), "day": (7, 19), "night": (-5, 8)}[period]
    return (max if variable == "temp_max" else min)(model[city, f"temperature_2m_previous_day{lead}", f"{local(day, h, city):%Y-%m-%dT%H:%M}"] for h in range(first, last + 1))


db = duckdb.connect()
bad = checked = 0
columns = "source_key, city_key, variable_key, period, target_date, lead_days, forecast_value, observed_value, error, abs_error, sq_error, ingest_method"
for (source,) in db.execute(f"SELECT DISTINCT source_key FROM '{fact}' ORDER BY 1").fetchall():  # 100 from each, so small sources are tested too
    rows = db.execute(f"SELECT {columns} FROM '{fact}' WHERE source_key = ? ORDER BY ALL", [source]).fetchall()
    for r in random.Random(seed).sample(rows, min(100, len(rows))):
        source, city, variable, period, day, lead = r[:6]
        f, o = forecast(source, city, variable, period, day, lead, r[11]), truth(city, "rain" if variable.startswith("precip") else variable, period, day)
        checked += 1
        if f is None or o is None or any(abs(a - b) > 1e-6 for a, b in zip((f, o, f - o, abs(f - o), (f - o) ** 2), r[6:11])):
            bad += 1
            print("MISMATCH", r, "expected", f, o)
print(f"seed {seed}: {checked - bad} of {checked} random rows match")

for variable, period in (("temp_max", "daily"), ("temp_min", "daily"), ("temp_max", "day"), ("temp_min", "night")):
    mae = {s: [m for (m,) in db.execute(f"SELECT avg(abs_error) FROM '{fact}' WHERE variable_key = ? AND period = ? AND source_key = ? GROUP BY lead_days ORDER BY lead_days",
                                        [variable, period, s]).fetchall()] for s in ("nws_official", "openmeteo_gfs", "nws_mos", "climatology", "persistence")}
    for s, m in mae.items():
        if m:
            print(variable, period.ljust(5), s.ljust(14), " ".join(f"{x:5.2f}" for x in m))
    for s in ("nws_official", "openmeteo_gfs", "nws_mos"):
        m = mae[s]
        if len(m) > 5 and not m[0] < m[3] < m[5]:
            bad += 1
            print(f"IMPLAUSIBLE: {s} error does not grow with days ahead")
        if m and m[0] >= mae["climatology"][0]:
            bad += 1
            print(f"IMPLAUSIBLE: {s} one day ahead loses to the long-term normal")
sys.exit(bool(bad))
