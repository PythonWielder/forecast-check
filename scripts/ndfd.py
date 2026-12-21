"""Past official forecasts from NOAA's public NDFD archive, for days before our own archive began.

    pip install -r requirements-ndfd.txt
    python scripts/ndfd.py 2021-03-17 2026-12-20     extract, one small file a day. Safe to stop and run again
    python scripts/ndfd.py 2021-03-17 2026-12-20 2   the same with 2 workers instead of 6, when memory is short
    python scripts/ndfd.py pack                      write the raw files the transform reads

Reads the copy in force at 12:00 UTC, like the live archive, and keeps five grid points from each national grid.
Files are streamed and dropped, so this needs bandwidth but no disk. The bucket is free to read.
"""
import gzip
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parent.parent
DAYS = ROOT / "data/ndfd"
BUCKET = "https://noaa-ndfd-pds.s3.amazonaws.com"
ELEMENTS = {"maxt": "YGUZ", "mint": "YHUZ", "pop12": "YDUZ"}  # the lower 48 states. 98 is days 1 to 3, 97 days 4 to 7
OLDEST = timedelta(hours=18)  # the live archive's rule: an older copy than this is a gap
FARTHEST_KM = 3


def fetch(url):
    for wait in (2, 8, 30, None):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def in_force(element, part, noon):
    """The newest file issued by noon UTC, or None."""
    for day in (noon, noon - timedelta(days=1)):
        prefix = f"wmo/{element}/{day:%Y/%m/%d}/{ELEMENTS[element]}{part}_KWBN_"
        listing = fetch(f"{BUCKET}/?list-type=2&prefix={quote(prefix)}").decode()
        found = [(datetime.strptime(stamp, "%Y%m%d%H%M"), key) for key, stamp in re.findall(r"<Key>([^<]+_(\d{12}))</Key>", listing)]
        found = [f for f in found if noon - OLDEST <= f[0] <= noon]
        if found:
            return max(found)
    return None


def messages(data):
    at = 0
    while (at := data.find(b"GRIB", at)) >= 0:
        size = int.from_bytes(data[at + 8:at + 16], "big")
        if data[at + size - 4:at + size] != b"7777":
            raise ValueError("a grid is cut short")
        yield data[at:at + size]
        at += size


@cache
def points(grid):
    """Where the grid point nearest each city sits in the list of values. Searching is slow, so once per grid."""
    import eccodes
    handle, found = points.handle, {}
    values, width, zigzag = eccodes.codes_get_values(handle), eccodes.codes_get(handle, "Nx"), eccodes.codes_get(handle, "alternativeRowScanning")
    for c in yaml.safe_load((ROOT / "config/locations.yml").read_text(encoding="utf-8"))["cities"]:
        near = eccodes.codes_grib_find_nearest(handle, c["lat"], c["lon"])[0]
        if near["distance"] > FARTHEST_KM:
            raise ValueError(f"nearest point to {c['city_key']} is {near['distance']:.0f} km away")
        row, column = divmod(near["index"], width)
        at = row * width + (width - 1 - column if zigzag and row % 2 else column)  # every other row is stored backwards
        if abs(values[at] - near["value"]) > 1e-6:
            raise ValueError(f"the grid is laid out in a way this cannot read, at {c['city_key']}")
        found[c["city_key"]] = at
    return found


def read(data):
    """(end of the 12 hours, unit, {city: value}) for each grid in a file."""
    import eccodes
    for message in messages(data):
        handle = eccodes.codes_new_from_message(message)
        try:
            get = lambda key: eccodes.codes_get(handle, key)  # noqa: E731
            eccodes.codes_set(handle, "missingValue", 1e20)
            points.handle = handle
            where = points(tuple(get(k) for k in ("Nx", "Ny", "latitudeOfFirstGridPointInDegrees", "longitudeOfFirstGridPointInDegrees", "DxInMetres", "LoVInDegrees", "scanningMode")))
            grid = eccodes.codes_get_values(handle)
            end = datetime.strptime(f"{get('validityDate')}{get('validityTime'):04d}", "%Y%m%d%H%M")
            kind = (get("discipline"), get("parameterCategory"), get("parameterNumber"))
            yield end.isoformat(), kind, {city: None if grid[i] > 1e19 else round(float(grid[i]), 2) for city, i in where.items()}
        finally:
            eccodes.codes_release(handle)


def one_day(day, folder=DAYS, elements=tuple(ELEMENTS)):
    path = folder / f"{day}.json"
    if path.exists():
        return day, "kept", 0
    noon, out, size = datetime(day.year, day.month, day.day, 12), [], 0
    try:
        for element in elements:
            for part in ("98", "97"):
                if (found := in_force(element, part, noon)) is None:
                    continue
                issued, key = found
                data = fetch(f"{BUCKET}/{quote(key)}")
                size += len(data)
                out += [{"element": element, "issued_at": issued.isoformat(), "key": key, "end": end, "kind": kind, "values": values} for end, kind, values in read(data)]
    except Exception as e:  # leave no file, so the next run tries this day again
        return day, f"{type(e).__name__}: {e}", size
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".part").write_text(json.dumps(out), encoding="utf-8")
    os.replace(path.with_suffix(".part"), path)
    return day, "read", size


def extract(first, last, folder=DAYS, elements=tuple(ELEMENTS), workers=6):
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    began, total, failed = time.time(), 0, []
    with ProcessPoolExecutor(workers) as pool:
        for n, (day, result, size) in enumerate(pool.map(one_day, days, [folder] * len(days), [elements] * len(days)), 1):
            total += size
            if result not in ("read", "kept"):
                failed.append(day)
                print(day, result, flush=True)
            if n % 30 == 0 or n == len(days):
                print(f"{n}/{len(days)} days, {total / 1e9:.2f} GB, {time.time() - began:.0f} s", flush=True)
    print("failed:", len(failed))
    return not failed


def pack(folder=DAYS, out=ROOT / "data/raw/source=nws_official/product=ndfd/ingest_date=backfill"):
    """One raw file per city and year, holding every value as NOAA gave it and the file it came from."""
    kinds, rows = {"maxt": [0, 0, 4], "mint": [0, 0, 5], "pop12": [0, 1, 8]}, {}
    for path in sorted(folder.glob("*.json")):
        for grid in json.loads(path.read_text(encoding="utf-8")):
            if grid["kind"] != kinds[grid["element"]]:
                raise ValueError(f"{grid['key']} holds something else: {grid['kind']}")
            for city, value in grid["values"].items():
                row = {"day": path.stem, "value": value, **{k: grid[k] for k in ("element", "issued_at", "end", "key")}}
                year, same = rows.setdefault((city, path.stem[:4]), {}), (path.stem, grid["element"], grid["end"])
                if same not in year or year[same]["issued_at"] < row["issued_at"]:  # the two files can overlap: the newer one counts
                    year[same] = row
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out.mkdir(parents=True, exist_ok=True)
    for (city, year), found in rows.items():
        meta = {"city_key": city, "product": "ndfd", "issued_at": None, "fetched_at": stamp, "url": f"{BUCKET}/wmo/"}
        (out / f"{city}_{year}.json.gz").write_bytes(gzip.compress(json.dumps({"meta": meta, "body": json.dumps(list(found.values()))}).encode(), mtime=0))
        print(city, year, len({r["day"] for r in found.values()}), "days", len(found), "values")


if __name__ == "__main__":
    if sys.argv[1:] == ["pack"]:
        sys.exit(pack())
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    sys.exit(not extract(*(date.fromisoformat(a) for a in sys.argv[1:3]), workers=int((sys.argv[3:] or [6])[0])))
