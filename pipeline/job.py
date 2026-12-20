"""The transform in Lambda: copy what is needed from S3, run it, copy the results back, manifest last."""
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import transform

WORK = Path("/tmp/work")


def listed(s3, bucket, prefix, after=""):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix, StartAfter=after):
        yield from (o["Key"] for o in page.get("Contents", []))


def folders(s3, bucket, prefix):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix, Delimiter="/"):
        yield from (p["Prefix"] for p in page.get("CommonPrefixes", []))


def run(s3, raw_bucket, data_bucket, cities, root=WORK, now=None):
    now = now or datetime.now(timezone.utc)
    shutil.rmtree(root, ignore_errors=True)

    def get(bucket, key):
        (root / key).parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(bucket, key, str(root / key))

    def put(path, cache="private, no-store"):
        kind = "application/json" if path.suffix == ".json" else "application/octet-stream"
        s3.upload_file(str(path), data_bucket, path.relative_to(root).as_posix(), ExtraArgs={"ContentType": kind, "CacheControl": cache})

    root.mkdir(parents=True)
    for key in [*listed(s3, data_bucket, "state/transform.json"), *listed(s3, data_bucket, "marts/v1/manifest.json"), *listed(s3, data_bucket, "curated/forecast/"),
                *listed(s3, data_bucket, "curated/observation/")]:
        get(data_bucket, key)
    state = root / transform.STATE_KEY
    first = datetime.fromisoformat(json.loads(state.read_text())["last_good"]).date() - timedelta(days=transform.LOOK_BACK)
    for source in folders(s3, raw_bucket, "raw/"):
        for product in folders(s3, raw_bucket, source):
            for key in listed(s3, raw_bucket, f"{product}ingest_date=2", f"{product}ingest_date={first}/"):  # "2" leaves out backfill
                get(raw_bucket, key)
    try:
        changed, manifest = transform.run(root, cities, now)
    finally:
        if json.loads(state.read_text())["runs"].get(now.date().isoformat(), {}).get("ok") is not True:
            put(state)  # record the failure even though nothing is published
    for path in changed:
        put(path)
    for path in sorted((root / "marts/v1" / manifest["version"]).iterdir()):
        put(path, "public, max-age=31536000, immutable")
    put(root / "marts/v1/manifest.json", "public, max-age=60, s-maxage=300")
    put(state)
    for old in sorted(folders(s3, data_bucket, "marts/v1/"))[:-transform.KEEP_VERSIONS]:
        for key in listed(s3, data_bucket, old):
            s3.delete_object(Bucket=data_bucket, Key=key)


def too_soon(state, now):
    """A run in the last five minutes, good or bad. Keeps a runaway loop cheap until the breaker stops it."""
    return any(now - datetime.fromisoformat(r["at"]) < timedelta(minutes=5) for r in state["runs"].values())


def handler(event, context):
    import boto3
    s3 = boto3.client("s3")
    if too_soon(json.loads(s3.get_object(Bucket=os.environ["DATA_BUCKET"], Key=transform.STATE_KEY)["Body"].read()), datetime.now(timezone.utc)):
        print("Skipped: the last run was under five minutes ago")
        return
    cities = json.loads((Path(__file__).parent / "locations.json").read_text(encoding="utf-8"))
    run(s3, os.environ["RAW_BUCKET"], os.environ["DATA_BUCKET"], cities)
