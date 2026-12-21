"""Publish to S3. Safe to repeat.

    python scripts/publish.py raw     backfilled raw files (never overwrites a different file name)
    python scripts/publish.py marts   a full rebuild: curated files, results, then the manifest
    python scripts/publish.py site    web/dist, then refresh CloudFront's copy
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import boto3

os.chdir(Path(__file__).resolve().parent.parent)
session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
stack = session.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]
out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
data = f"s3://{out['DataBucketName']}"


def s3(*args):
    subprocess.run(["aws", "s3", *args, "--only-show-errors"], check=True)


def confirm_live():
    """A publish only counts once visitors get the new page."""
    built = Path("web/dist/index.html").read_bytes()
    for _ in range(30):
        if urllib.request.urlopen(f"https://{out['Address']}/", timeout=20).read() == built:
            return
        time.sleep(10)
    raise SystemExit("The live page still differs from the build after 5 minutes")


for what in sys.argv[1:]:
    if what == "raw":
        s3("sync", "data/raw", f"s3://{out['RawBucketName']}/raw", "--size-only")
    elif what == "marts":
        version = json.loads(Path("data/marts/v1/manifest.json").read_text())["version"]
        s3("sync", "data/curated", f"{data}/curated", "--delete", "--cache-control", "private, no-store")
        s3("sync", f"data/marts/v1/{version}", f"{data}/marts/v1/{version}", "--cache-control", "public, max-age=31536000, immutable")
        s3("cp", "data/marts/v1/manifest.json", f"{data}/marts/v1/manifest.json", "--cache-control", "public, max-age=60, s-maxage=300")
        s3("cp", "data/state/transform.json", f"{data}/state/transform.json")
    elif what == "site":
        forever = ("--cache-control", "public, max-age=31536000, immutable")
        s3("sync", "web/dist/assets", f"{data}/site/assets", "--exclude", "packed/*", *forever)
        for kind, name in (("application/wasm", "*.wasm"), ("text/javascript", "*.js")):  # already compressed by the build
            s3("sync", "web/dist/assets/packed", f"{data}/site/assets/packed", "--exclude", "*", "--include", name, "--content-type", kind, "--content-encoding", "br", *forever)
        s3("sync", "web/dist", f"{data}/site", "--delete", "--exclude", "assets/*", "--cache-control", "public, max-age=0, s-maxage=86400, must-revalidate")
        session.client("cloudfront").create_invalidation(
            DistributionId=out["DistributionId"],
            InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(time.time_ns())})
        confirm_live()
    else:
        raise SystemExit(__doc__)
    print("published", what)
