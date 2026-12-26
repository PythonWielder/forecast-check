"""Daily job: save what each archive has published since the last good run, untouched.

Standard library and boto3 only. Reading the files is the transform's work, so a changed format is still saved.
"""
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

STATE_KEY = "state/collect.json"
LEADS = range(1, 8)
CATCH_UP_DAYS = 60  # the most one run asks for. After a longer outage, each run takes the next 60 days
# The cost breaker pauses this job after 25 minutes of running in one hour, and a run where everything fails is retried twice.
# So one address gets about 2 minutes, a source that does not answer is skipped, and no request starts after 6 minutes.
RETRY_SECONDS = 90
RUN_SECONDS = 360
IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request"


def fetch(url, tries=4, retry_seconds=RETRY_SECONDS):
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["USER_AGENT"]})
    began = time.monotonic()
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if attempt == tries - 1 or time.monotonic() - began > retry_seconds or (e.code < 500 and e.code != 429):
                raise
        except OSError:
            if attempt == tries - 1 or time.monotonic() - began > retry_seconds:
                raise
        time.sleep(10 * (attempt + 1))


# Each function builds the address for one city from first to last day, both included (UTC)
def openmeteo_url(city, first, last):
    names = ("temperature_2m", "precipitation", "precipitation_probability")
    return "https://previous-runs-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": city["lat"], "longitude": city["lon"], "elevation": city["elevation_m"], "models": "gfs_seamless",
        "start_date": first, "end_date": last, "hourly": ",".join(f"{n}_previous_day{d}" for n in names for d in LEADS),
        "temperature_unit": "fahrenheit", "precipitation_unit": "inch"}, safe=",")


def ghcn_url(city, first, last):
    return "https://www.ncei.noaa.gov/access/services/data/v1?" + urllib.parse.urlencode({
        "dataset": "daily-summaries", "stations": city["ghcn_id"], "startDate": first, "endDate": last,
        "dataTypes": "TMAX,TMIN,PRCP,SNOW", "units": "standard", "includeAttributes": "true", "format": "json"}, safe=",")


def mos_url(model):
    return lambda city, first, last: f"{IEM}/mos.py?" + urllib.parse.urlencode({
        "station": city["station_id"], "model": model, "sts": f"{first}T00:00Z", "ets": f"{last}T23:59Z", "format": "csv"}, safe=":")


def asos_url(city, first, last):
    return f"{IEM}/asos.py?" + urllib.parse.urlencode([
        ("station", city["station_id"][1:]), ("data", "tmpf"), ("data", "p01i"), ("data", "metar"),
        ("sts", f"{first}T00:00Z"), ("ets", f"{last}T23:59Z"), ("tz", "Etc/UTC"), ("format", "onlycomma"),
        ("report_type", "3"), ("report_type", "4"), ("missing", "M"), ("trace", "T")], safe=":/")


def has_rows(header):
    def check(text):
        lines = text.split("\n", 2)
        if not lines[0].startswith(header) or len(lines) < 2 or not lines[1].strip():
            raise ValueError("unrecognized format")
    return check


def has_hours(text):
    if "temperature_2m_previous_day1" not in json.loads(text)["hourly"]:
        raise ValueError("unrecognized format")


def has_days(text):
    if not any("TMAX" in r for r in json.loads(text)):
        raise ValueError("unrecognized format")


# (name, raw source, product, address, days always fetched again, seconds between requests, quick format check)
SOURCES = [
    ("GFS model", "openmeteo_gfs", "previous_runs", openmeteo_url, 5, 2, has_hours),
    ("NOAA daily records", "ghcn_daily", "daily", ghcn_url, 60, 1, has_days),
    ("MOS, short range", "iem_mos", "GFS", mos_url("GFS"), 2, 6, has_rows("runtime,ftime,model")),
    ("MOS, extended range", "iem_mos", "MEX", mos_url("MEX"), 2, 6, has_rows("runtime,ftime,model")),
    ("Airport readings", "iem_asos", "reports", asos_url, 4, 6, has_rows("station,valid,tmpf,p01i,metar")),
]


def record(city, product, url, text, stamp):
    return json.dumps({"meta": {"city_key": city["city_key"], "product": product, "issued_at": None, "fetched_at": stamp, "url": url,
                                "sha256": hashlib.sha256(text.encode()).hexdigest()}, "body": text})


def run(store, cities, now=None, get=fetch, sleep=time.sleep, clock=time.monotonic):
    began = clock()
    now = now or datetime.now(timezone.utc)
    stamp, run_id, today = now.isoformat(timespec="seconds"), now.strftime("%Y%m%dT%H%M%SZ"), now.date()
    state = store.read_json(STATE_KEY) or {"good_through": {}, "runs": {}}
    # Every source starts at zero and the state is saved after each one, so a run that is cut off keeps what it got
    result, problems = {name: {"good": 0, "of": len(cities)} for name, *_ in SOURCES}, []
    # A repeated run on the same day replaces that day's entry
    state["runs"][today.isoformat()] = {"at": stamp, "sources": result}
    state["runs"] = dict(sorted(state["runs"].items())[-400:])
    for name, source, product, address, again, pause, check in SOURCES:
        for city in cities:
            if clock() - began > RUN_SECONDS:
                problems.append(f"{name}, {city['city_key']}: skipped, the run was taking too long")
                continue
            key = f"{source}/{product}/{city['city_key']}"
            through = date.fromisoformat(state["good_through"].get(key, today.isoformat()))
            first = min(through, today) - timedelta(days=again)
            last = min(today, first + timedelta(days=again + CATCH_UP_DAYS))
            url = address(city, first, last)
            try:
                text = get(url)
                store.write_raw(f"raw/source={source}/product={product}/ingest_date={today}/{city['city_key']}_{run_id}.json.gz",
                                record(city, product, url, text, stamp))
                check(text)
                state["good_through"][key] = last.isoformat()
                result[name]["good"] += 1
            except Exception as e:
                problems.append(f"{name}, {city['city_key']}: {type(e).__name__} {e}"[:200])
                if isinstance(e, OSError) and not isinstance(e, urllib.error.HTTPError):
                    break  # no answer at all: the other cities would only wait too. The next run catches up
            sleep(pause)
        store.write_json(STATE_KEY, state)
    print(json.dumps({"sources": result, "problems": problems}))
    if not any(r["good"] for r in result.values()):
        raise RuntimeError("no source could be reached")  # a failed run, so it is retried
    return problems


def handler(event, context):
    from store import S3Store
    cities = json.loads((Path(__file__).parent / "locations.json").read_text(encoding="utf-8"))
    run(S3Store(os.environ["RAW_BUCKET"], os.environ["DATA_BUCKET"]), cities)
