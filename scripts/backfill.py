"""One-time history download into data/raw, in the same layout as S3. Resumable: existing files are skipped.

    python scripts/backfill.py openmeteo ghcn
    aws s3 sync data/raw s3://<raw bucket>/raw     (publish)
"""
import gzip
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CITIES = yaml.safe_load((ROOT / "config/locations.yml").read_text(encoding="utf-8"))["cities"]
USER_AGENT = "forecast-check (https://weather.sharlay.com)"
LEADS = range(1, 8)


def get(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=120) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"{e.code} {e.read()[:300]} {url}") from e
        except OSError:
            pass
        time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"gave up on {url}")


def save(source, product, city, label, url, pause):
    folder = ROOT / f"data/raw/source={source}/product={product}/ingest_date=backfill"
    path = folder / f"{city['city_key']}_{label}.json.gz"
    if path.exists():
        return
    text = get(url)
    meta = {"city_key": city["city_key"], "product": product, "issued_at": None, "url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(text.encode()).hexdigest()}
    folder.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(gzip.compress(json.dumps({"meta": meta, "body": text}).encode(), mtime=0))
    partial.replace(path)
    print(path.name, len(text), flush=True)
    time.sleep(pause)


def openmeteo(city, end):
    """GFS at fixed 1 to 7 day offsets, by calendar quarter, in UTC."""
    names = ("temperature_2m", "precipitation", "precipitation_probability")
    hourly = ",".join(f"{n}_previous_day{d}" for n in names for d in LEADS)
    start = date(2021, 1, 1)
    while start <= end:
        following = date(start.year + (start.month == 10), (start.month + 2) % 12 + 1, 1)
        last = min(following - timedelta(days=1), end)
        query = urllib.parse.urlencode({
            "latitude": city["lat"], "longitude": city["lon"], "elevation": city["elevation_m"], "models": "gfs_seamless",
            "start_date": max(start, date(2021, 3, 1)), "end_date": last, "hourly": hourly,
            "temperature_unit": "fahrenheit", "precipitation_unit": "inch"}, safe=",")
        save("openmeteo_gfs", "previous_runs", city, f"{start}_{last}",
             f"https://previous-runs-api.open-meteo.com/v1/forecast?{query}", 4)
        start = following


def ghcn(city, end):
    query = urllib.parse.urlencode({
        "dataset": "daily-summaries", "stations": city["ghcn_id"], "startDate": "1991-01-01", "endDate": end,
        "dataTypes": "TMAX,TMIN,PRCP", "units": "standard", "includeAttributes": "true", "format": "json"}, safe=",")
    save("ghcn_daily", "daily", city, f"1991-01-01_{end}", f"https://www.ncei.noaa.gov/access/services/data/v1?{query}", 2)


def snow(city, end):
    query = urllib.parse.urlencode({
        "dataset": "daily-summaries", "stations": city["ghcn_id"], "startDate": "1991-01-01", "endDate": end,
        "dataTypes": "SNOW", "units": "standard", "includeAttributes": "true", "format": "json"}, safe=",")
    save("ghcn_snow", "daily", city, f"1991-01-01_{end}", f"https://www.ncei.noaa.gov/access/services/data/v1?{query}", 2)


if __name__ == "__main__":
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    for source in sys.argv[1:]:
        for city in CITIES:
            {"openmeteo": openmeteo, "ghcn": ghcn, "snow": snow}[source](city, yesterday)
