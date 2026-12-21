"""Turn raw files into rows. No database and no network here, so every rule can be tested with a small sample.

Three windows, all in local standard time, which never shifts for daylight saving:
  daily  midnight to midnight, the day NOAA's records use
  day    highs 7 AM to 7 PM, rain 12 to 24 UTC
  night  lows 7 PM to 8 AM, rain 0 to 12 UTC. A night belongs to the date it ends on
"""
import csv
import gzip
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, urlparse

LEADS = range(1, 8)
HOUR = timedelta(hours=1)
STANDARD_HOUR = 12  # UTC. The standard daily issue is whatever was in force at this hour


class Raw:
    def __init__(self, path, folder):
        self.path = path
        record = self.record()
        self.meta, self.body = record["meta"], record["body"]
        self.city, self.fetched = self.meta["city_key"], self.meta["fetched_at"]
        self.key = "raw/" + path.relative_to(folder).as_posix()
        self.backfill = "/ingest_date=backfill/" in self.key

    def record(self):
        return json.loads(gzip.decompress(self.path.read_bytes()))

    def __getattr__(self, name):
        """After del raw.body, read it again when asked: hundreds of forecasts do not fit in the job's memory at once."""
        if name == "body":
            return self.record()["body"]
        raise AttributeError(name)


def raw_paths(folder, source, product="*", since=None):
    """Files in a fixed order. With since, only those saved on or after that date, never the one-time backfill."""
    for path in sorted(Path(folder).glob(f"source={source}/product={product}/ingest_date=*/*.json.gz")):
        saved = path.parent.name.split("=")[1]
        if since is None or (saved != "backfill" and saved >= since.isoformat()):
            yield path


def number(text):
    text = (text or "").strip()
    return float(text) if text else None


def utc(day, hour=0):
    return datetime(day.year, day.month, day.day) + timedelta(hours=hour)


def temp_window(day, period, offset):
    """First and last moment, in UTC."""
    return (utc(day, 7 - offset), utc(day, 19 - offset)) if period == "day" else (utc(day, -5 - offset), utc(day, 8 - offset))


def rain_window(day, period):
    return (utc(day, 12), utc(day, 24)) if period == "day" else (utc(day, 0), utc(day, 12))


# ---- What happened: (city, date, period, variable, value or None, fetched, raw key) ----

def ghcn(raw, offset=None):
    """A value that failed NOAA's own checks, or was withdrawn, becomes None, which replaces the earlier copy."""
    asked = parse_qs(urlparse(raw.meta["url"]).query)["dataTypes"][0].split(",")
    names = {"TMAX": "temp_max", "TMIN": "temp_min", "PRCP": "precip", "SNOW": "snow"}
    for r in json.loads(raw.body):
        for field in asked:
            flags = ((r.get(field + "_ATTRIBUTES") or "") + ",,").split(",")
            yield raw.city, date.fromisoformat(r["DATE"]), "daily", names[field], None if flags[1].strip() else number(r.get(field)), raw.fetched, raw.key


SPIKE = 15  # degrees
BEYOND_REPORTS = 8  # degrees


def without_spikes(readings):
    """Drop faulty readings: far above or far below both the 3 hours before and the 3 hours after. After a front, one side agrees."""
    kept, start, end = [], 0, 0
    for i, (at, value) in enumerate(readings):
        while readings[start][0] < at - 3 * HOUR:
            start += 1
        while end < len(readings) and readings[end][0] <= at + 3 * HOUR:
            end += 1
        before, after = [v for _, v in readings[start:i]], [v for _, v in readings[i + 1:end]]
        if before and after:
            gaps = value - median(before), value - median(after)
            if min(gaps) > SPIKE or max(gaps) < -SPIKE:
                continue
        kept.append((at, value))
    return kept


SIX_HOUR = re.compile(r" ([12])([01])(\d{3})(?= |$)")


def asos(raw, offset):
    """Airport reports to daytime highs, overnight lows and 12-hour rain. Only windows with nearly every hour count."""
    readings, temps, rain, extremes = [], {}, {}, {}
    for r in csv.DictReader(io.StringIO(raw.body)):
        at = datetime.fromisoformat(r["valid"])
        hour = at.replace(minute=0)
        if r["tmpf"] not in ("M", "") and -60 <= float(r["tmpf"]) <= 130:
            readings.append((at, float(r["tmpf"])))
        if r["p01i"] not in ("M", "") and (r["p01i"] == "T" or float(r["p01i"]) <= 5):  # inches an hour; more is a fault
            # The total grows until the routine report near the end of the hour, so the largest is the hour's total
            rain[hour] = max(rain.get(hour, 0.0), 0.0 if r["p01i"] == "T" else float(r["p01i"]))
        if at.hour % 6 == 5 and at.minute >= 45:
            for kind, sign, tenths in SIX_HOUR.findall(r["metar"].partition(" RMK ")[2]):
                extremes[hour, kind] = round(int(tenths) / 10 * (-1 if sign == "1" else 1) * 9 / 5 + 32)
    for at, value in without_spikes(sorted(readings)):
        temps.setdefault(at.replace(minute=0), []).append(value)
    if not temps:
        return
    fetched = datetime.fromisoformat(raw.fetched).astimezone(timezone.utc).replace(tzinfo=None)
    day, last = min(temps).date(), max(temps).date() + timedelta(days=1)
    while day <= last:
        for period, kind, variable, pick in (("day", "1", "temp_max", max), ("night", "2", "temp_min", min)):
            start, end = temp_window(day, period, offset)
            hours = [start + i * HOUR for i in range(int((end - start) / HOUR))]
            if end + HOUR < fetched and sum(h in temps for h in hours) >= len(hours) - 1:
                values = [v for h in hours for v in temps.get(h, ())]
                # A six-hour extreme catches peaks between reports. Use it only if its six hours are inside the window,
                # and only near the reports themselves, because a faulty reading also ends up in the extreme
                for h in hours:
                    nearby = [v for i in range(6) for v in temps.get(h - i * HOUR, ())]
                    if (h, kind) in extremes and h - 5 * HOUR >= start and nearby and abs(extremes[h, kind] - pick(nearby)) <= BEYOND_REPORTS:
                        values.append(extremes[h, kind])
                yield raw.city, day, period, variable, pick(values), raw.fetched, raw.key
            start, end = rain_window(day, period)
            hours = [start + i * HOUR for i in range(12)]
            total, known = sum(rain.get(h, 0.0) for h in hours), sum(h in rain for h in hours)
            if end + HOUR < fetched and (known == 12 or total >= 0.01):
                yield raw.city, day, period, "precip", round(total, 2), raw.fetched, raw.key
        day += timedelta(days=1)


# ---- What was forecast: (source, city, period, variable, date, lead, value, issued, lead method, ingest method, fetched, raw key) ----

def openmeteo(raws, offset):
    """GFS hourly values at fixed offsets. The files given are joined first, because a file boundary can cut a local day in two."""
    hours = {}
    for raw in raws:
        body = json.loads(raw.body)["hourly"]
        times = [datetime.fromisoformat(t) for t in body["time"]]
        for lead in LEADS:
            for name, column in (("temp", "temperature_2m"), ("rain", "precipitation")):
                values = hours.setdefault((name, lead), {})
                values.update((t, (v, raw)) for t, v in zip(times, body[f"{column}_previous_day{lead}"]) if v is not None)
    days = sorted({t.date() for values in hours.values() for t in values})
    for day in days:
        midnight = utc(day, -offset)
        (d0, d1), (n0, n1) = temp_window(day, "day", offset), temp_window(day, "night", offset)
        # Temperatures are readings, so both ends count. Rain is the total for the hour before, so the first end does not
        wanted = [("daily", "temp", midnight, midnight + 23 * HOUR, ("temp_max", "temp_min")), ("day", "temp", d0, d1, ("temp_max",)), ("night", "temp", n0, n1, ("temp_min",)),
                  ("daily", "rain", midnight + HOUR, midnight + 24 * HOUR, ("precip_event",))]
        wanted += [(p, "rain", rain_window(day, p)[0] + HOUR, rain_window(day, p)[1], ("precip_event",)) for p in ("day", "night")]
        for lead in LEADS:
            for period, name, first, last, variables in wanted:
                found = [hours[name, lead].get(first + i * HOUR) for i in range(int((last - first) / HOUR) + 1)]
                if None in found:
                    continue
                values, raw = [v for v, _ in found], found[-1][1]
                for variable in variables:
                    value = float(round(sum(values), 3) >= 0.01) if name == "rain" else (max if variable == "temp_max" else min)(values)
                    yield "openmeteo_gfs", raw.city, period, variable, day, lead, value, None, "fixed_offset", "archive", raw.fetched, raw.key


def mos(raw, offset=None):
    """Only the 00 UTC run, the newest one out by the standard hour. Short-range MOS for 1 and 2 days ahead, extended MOS after that."""
    for r in csv.DictReader(io.StringIO(raw.body)):
        if not r["runtime"].endswith(" 00:00:00"):
            continue
        issued, at = datetime.fromisoformat(r["runtime"]), datetime.fromisoformat(r["ftime"])
        if at.hour not in (0, 12):
            continue
        period, day = ("day", at.date() - timedelta(days=1)) if at.hour == 0 else ("night", at.date())
        lead = (day - issued.date()).days
        if lead not in LEADS or (raw.meta["product"] == "GFS") != (lead <= 2):
            continue
        for column, variable, low, high, scale in (("n_x", "temp_max" if period == "day" else "temp_min", -60, 130, 1), ("p12", "precip_prob", 0, 100, 100)):
            value = number(r[column])
            if value is not None and low <= value <= high:
                yield "nws_mos", raw.city, period, variable, day, lead, value / scale, issued, "issue_date", "archive", raw.fetched, raw.key


def standard_issues(raws, days):
    """For each day, the last copy saved by the standard hour. Returns {day: raw}."""
    found = {}
    for day in days:
        limit = utc(day, STANDARD_HOUR) + timedelta(minutes=30)  # the hourly job runs at 7 minutes past
        before = [r for r in raws if r.meta["issued_at"] and naive(r.fetched) <= limit and naive(r.meta["issued_at"]) >= limit - timedelta(hours=18)]
        if before:
            found[day] = max(before, key=lambda r: (r.fetched, r.key))
    return found


def naive(text):
    return datetime.fromisoformat(text).astimezone(timezone.utc).replace(tzinfo=None)


def grid_start(valid_time):
    return naive(valid_time.split("/")[0])


def official(grids, forecasts, offset, days):
    """Highs and lows from the gridpoint data, rain chance from the 12-hour periods, at each day's standard issue."""
    for day, raw in standard_issues(grids, days).items():
        properties = json.loads(raw.body)["properties"]
        for series, period, variable in (("maxTemperature", "day", "temp_max"), ("minTemperature", "night", "temp_min")):
            if properties[series]["uom"] != "wmoUnit:degC":
                raise ValueError(f"{series} unit is {properties[series]['uom']}")
            for v in properties[series]["values"]:
                start = grid_start(v["validTime"])
                for lead in LEADS:
                    target = day + timedelta(days=lead)
                    if v["value"] is not None and start == temp_window(target, period, offset)[0]:
                        yield official_row(raw, period, variable, target, lead, round(v["value"] * 9 / 5 + 32, 1))
    for day, raw in standard_issues(forecasts, days).items():
        for p in json.loads(raw.body)["properties"]["periods"]:
            chance = (p.get("probabilityOfPrecipitation") or {}).get("value")
            end = datetime.fromisoformat(p["endTime"])
            target, lead = end.date(), (end.date() - day).days
            if chance is not None and lead in LEADS and end.hour in (6, 18):
                yield official_row(raw, "day" if p["isDaytime"] else "night", "precip_prob", target, lead, chance / 100)


def official_row(raw, period, variable, target, lead, value):
    return "nws_official", raw.city, period, variable, target, lead, value, naive(raw.meta["issued_at"]), "issue_date", "live", raw.fetched, raw.key


NDFD = {"maxt": ("day", "temp_max", -60, 130), "mint": ("night", "temp_min", -60, 130), "pop12": (None, "precip_prob", 0, 1)}


def ndfd(raw, offset=None):
    """The official forecast from NOAA's own archive, for days we have no copy of. Kelvin and percent, for 12 hours ending 00 or 12 UTC."""
    for r in json.loads(raw.body):
        end, (period, variable, low, high) = datetime.fromisoformat(r["end"]), NDFD[r["element"]]
        half = {0: "day", 12: "night"}.get(end.hour)
        if r["value"] is None or half is None or period not in (None, half):
            continue
        target = end.date() - timedelta(days=half == "day")
        lead = (target - date.fromisoformat(r["day"])).days
        value = r["value"] / 100 if variable == "precip_prob" else float(round(r["value"] * 9 / 5 - 459.67))  # whole degrees, stored as tenths of a kelvin
        if lead in LEADS and low <= value <= high:
            yield "nws_official", raw.city, half, variable, target, lead, value, datetime.fromisoformat(r["issued_at"]), "issue_date", "ndfd", raw.fetched, raw.key


def detail(raw):
    """Every value in one saved gridpoint file: (city, issued, fetched, valid from, hours, variable, value, text, unit, raw key)."""
    for name, series in json.loads(raw.body)["properties"].items():
        if not isinstance(series, dict) or not isinstance(series.get("values"), list):
            continue
        for v in series["values"]:
            days, hours = re.fullmatch(r"P(?:(\d+)D)?(?:T(\d+)H)?", v["validTime"].split("/")[1]).groups()
            plain = isinstance(v["value"], (int, float))
            yield (raw.city, naive(raw.meta["issued_at"]), naive(raw.fetched), grid_start(v["validTime"]), int(days or 0) * 24 + int(hours or 0), name,
                   float(v["value"]) if plain else None, None if plain or v["value"] is None else json.dumps(v["value"]), series.get("uom"), raw.key)
