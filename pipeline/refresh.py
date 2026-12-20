"""Hourly job: archive every new official forecast, then refresh live/current.json.

Standard library and boto3 only, so nothing here can age out of a dependency.
"""
import gzip
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.weather.gov"
PRODUCTS = {"forecast": "forecast", "hourly": "forecastHourly", "grid": "forecastGridData"}
LIVE_KEY = "live/current.json"
STATE_KEY = "state/refresh.json"


def fetch(url, tries=3):
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["NWS_USER_AGENT"], "Accept": "application/geo+json"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if attempt == tries - 1 or (e.code < 500 and e.code != 429):
                raise
        except OSError:
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


def entries(properties):
    """Fingerprint each forecast value except the first of each series.

    The API drops past hours and shortens the current one on every call. That is not a new
    forecast, so only values we have never seen count as a change.
    """
    if "periods" in properties:
        return {digest({k: v for k, v in p.items() if k != "number"}) for p in properties["periods"][1:]}
    return {
        digest([name, v])
        for name, series in properties.items()
        if isinstance(series, dict) and isinstance(series.get("values"), list)
        for v in series["values"][1:]
    }


def is_new(properties, previous):
    if not previous or properties["updateTime"] != previous["update_time"]:
        return True
    return not entries(properties) <= set(previous["entries"])


def to_f(quantity):
    value = (quantity or {}).get("value")
    if value is None:
        return None
    return round(value * 9 / 5 + 32, 1) if quantity["unitCode"].endswith("degC") else value


def live_forecast(properties):
    periods = [
        {
            "name": p["name"],
            "start": p["startTime"],
            "end": p["endTime"],
            "is_day": p["isDaytime"],
            "temp_f": p["temperature"] if p["temperatureUnit"] == "F" else round(p["temperature"] * 9 / 5 + 32),
            "rain_chance": (p.get("probabilityOfPrecipitation") or {}).get("value"),
            "short": p["shortForecast"],
        }
        for p in properties["periods"]
    ]
    if len(periods) < 12:
        raise ValueError(f"only {len(periods)} periods")
    for p in periods:
        if not -40 <= p["temp_f"] <= 120 or not 0 <= (p["rain_chance"] or 0) <= 100:
            raise ValueError("value out of range")
    return {"issued_at": properties["updateTime"], "periods": periods}


def run(store, cities, now=None, get=fetch):
    """store needs read_json(key), write_json(key, value) and write_raw(key, text)."""
    now = now or datetime.now(timezone.utc)
    stamp, run_id = now.isoformat(timespec="seconds"), now.strftime("%Y%m%dT%H%M%SZ")
    state = store.read_json(STATE_KEY) or {}
    live = store.read_json(LIVE_KEY) or {"cities": {}}
    saved, problems = 0, []

    for city in cities:
        key = city["city_key"]
        shown = live["cities"].setdefault(key, {})
        shown["city_name"], shown["time_zone"] = city["city_name"], city["time_zone"]
        try:
            links = json.loads(get(f"{API}/points/{city['lat']:.4f},{city['lon']:.4f}"))["properties"]
        except Exception as e:
            problems.append(f"{key} points: {type(e).__name__}")
            links = None
        for product, link in PRODUCTS.items() if links else ():
            try:
                url = links[link]
                text = get(url)
                # Archive before interpreting: a changed format must still be saved
                try:
                    properties = json.loads(text)["properties"]
                    fresh = is_new(properties, state.get(f"{key}/{product}"))
                    issued = properties["updateTime"]
                except (KeyError, TypeError, ValueError, AttributeError):
                    properties, fresh, issued = None, True, None
                if fresh:
                    meta = {
                        "city_key": key, "product": product, "issued_at": issued, "fetched_at": stamp,
                        "url": url, "sha256": hashlib.sha256(text.encode()).hexdigest(),
                    }
                    store.write_raw(
                        f"raw/source=nws_official/product={product}/ingest_date={now:%Y-%m-%d}/{key}_{run_id}.json.gz",
                        json.dumps({"meta": meta, "body": text}),
                    )
                    saved += 1
                if properties is None:
                    raise ValueError("unrecognized format")
                state[f"{key}/{product}"] = {"update_time": issued, "entries": sorted(entries(properties))}
                if product == "forecast":
                    shown["forecast"] = {**live_forecast(properties), "updated_at": stamp}
            except Exception as e:
                problems.append(f"{key} {product}: {type(e).__name__} {e}"[:200])
        try:
            o = json.loads(get(f"{API}/stations/{city['station_id']}/observations/latest"))["properties"]
            shown["observation"] = {
                "station": city["station_id"], "time": o["timestamp"],
                "temp_f": to_f(o.get("temperature")), "text": o.get("textDescription"),
            }
        except Exception as e:
            problems.append(f"{key} observation: {type(e).__name__}")

    store.write_json(STATE_KEY, state)
    live["generated_at"] = stamp
    store.write_json(LIVE_KEY, live)
    result = {"saved": saved, "problems": problems}
    print(json.dumps(result))
    if len(problems) >= len(cities) * 5 or not any(c.get("forecast", {}).get("updated_at") == stamp for c in live["cities"].values()):
        raise RuntimeError("no city could be refreshed")  # counts as a failed run, so it is retried
    return result


class S3Store:
    def __init__(self, raw_bucket, data_bucket):
        import boto3
        self.s3, self.raw, self.data = boto3.client("s3"), raw_bucket, data_bucket

    def read_json(self, key):
        try:
            return json.loads(self.s3.get_object(Bucket=self.data, Key=key)["Body"].read())
        except self.s3.exceptions.NoSuchKey:
            return None

    def write_json(self, key, value):
        self.s3.put_object(
            Bucket=self.data, Key=key, Body=json.dumps(value, separators=(",", ":")).encode(),
            ContentType="application/json", CacheControl="public, max-age=60, s-maxage=300",
        )

    def write_raw(self, key, text):
        self.s3.put_object(Bucket=self.raw, Key=key, Body=gzip.compress(text.encode(), mtime=0), ContentType="application/gzip")


def handler(event, context):
    cities = json.loads((Path(__file__).parent / "locations.json").read_text(encoding="utf-8"))
    return run(S3Store(os.environ["RAW_BUCKET"], os.environ["DATA_BUCKET"]), cities)
