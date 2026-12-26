"""One-time history download into data/raw, in the same layout as S3. Resumable: existing files are skipped.

    python scripts/backfill.py openmeteo ghcn mos asos
    python scripts/publish.py raw
"""
import gzip
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline import collect  # noqa: E402

CITIES = yaml.safe_load((ROOT / "config/locations.yml").read_text(encoding="utf-8"))["cities"]
os.environ.setdefault("USER_AGENT", "forecast-check (https://weather.sharlay.com)")


def save(source, product, city, label, url, pause):
    path = ROOT / f"data/raw/source={source}/product={product}/ingest_date=backfill/{city['city_key']}_{label}.json.gz"
    if path.exists():
        return
    text = collect.fetch(url, tries=8, retry_seconds=3600)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    partial.write_bytes(gzip.compress(collect.record(city, product, url, text, stamp).encode(), mtime=0))
    partial.replace(path)
    print(path.name, product, len(text), flush=True)
    time.sleep(pause)


def openmeteo(city, end):
    """GFS at fixed 1 to 7 day offsets, by calendar quarter."""
    start = date(2021, 1, 1)
    while start <= end:
        following = date(start.year + (start.month == 10), (start.month + 2) % 12 + 1, 1)
        last = min(following - timedelta(days=1), end)
        save("openmeteo_gfs", "previous_runs", city, f"{start}_{last}", collect.openmeteo_url(city, max(start, date(2021, 3, 1)), last), 4)
        start = following


def ghcn(city, end):
    save("ghcn_daily", "daily", city, f"1991-01-01_{end}", collect.ghcn_url(city, "1991-01-01", end), 2)


def years(first, end):
    return ((y, min(date(y, 12, 31), end)) for y in range(first, end.year + 1))


def mos(city, end):
    """From 2021, when the GFS comparison starts."""
    for model in ("GFS", "MEX"):
        for year, last in years(2021, end):
            save("iem_mos", model, city, f"{year}_{last}", collect.mos_url(model)(city, date(year, 1, 1), last), 8)


def asos(city, end):
    """From 2010, so every scored day has at least ten earlier years for its normal. Files overlap, so no night is cut in two."""
    for year, last in years(2010, end):
        save("iem_asos", "reports", city, f"{year}_{last}", collect.asos_url(city, date(year - 1, 12, 30), last), 8)


if __name__ == "__main__":
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    for source in sys.argv[1:]:
        for city in CITIES:
            {"openmeteo": openmeteo, "ghcn": ghcn, "mos": mos, "asos": asos}[source](city, yesterday)
