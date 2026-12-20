"""Publish to S3. Safe to repeat.

    python scripts/publish.py raw     backfilled raw files (never overwrites a different file name)
    python scripts/publish.py marts   results: versioned files first, manifest last
    python scripts/publish.py site    web/dist, then refresh CloudFront's copy
"""
import os
import subprocess
import sys
from pathlib import Path

import boto3

os.chdir(Path(__file__).resolve().parent.parent)
session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
stack = session.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]
out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
data = f"s3://{out['DataBucketName']}"


def s3(*args):
    subprocess.run(["aws", "s3", *args, "--only-show-errors"], check=True)


for what in sys.argv[1:]:
    if what == "raw":
        s3("sync", "data/raw", f"s3://{out['RawBucketName']}/raw", "--size-only")
    elif what == "marts":
        s3("sync", "data/out/marts", f"{data}/marts", "--exclude", "*manifest.json", "--cache-control", "public, max-age=31536000, immutable")
        s3("cp", "data/out/marts/v1/manifest.json", f"{data}/marts/v1/manifest.json", "--cache-control", "public, max-age=60, s-maxage=300")
    elif what == "site":
        s3("sync", "web/dist/assets", f"{data}/site/assets", "--cache-control", "public, max-age=31536000, immutable")
        s3("sync", "web/dist", f"{data}/site", "--delete", "--exclude", "assets/*", "--cache-control", "public, max-age=0, s-maxage=86400, must-revalidate")
        session.client("cloudfront").create_invalidation(
            DistributionId=out["DistributionId"],
            InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(os.times().elapsed)})
    else:
        raise SystemExit(__doc__)
    print("published", what)
