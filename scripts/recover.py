"""Rebuild everything from the permanent raw archive, check it, and publish. Safe to repeat.

    python scripts/recover.py
"""
import os
import subprocess
import sys
from pathlib import Path

import boto3

os.chdir(Path(__file__).resolve().parent.parent)
session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
raw = next(o["OutputValue"] for o in session.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]["Outputs"] if o["OutputKey"] == "RawBucketName")
for command in (
    ["aws", "s3", "sync", f"s3://{raw}/raw", "data/raw", "--size-only", "--only-show-errors"],
    [sys.executable, "-m", "pipeline.transform", "rebuild", "data"],
    [sys.executable, "scripts/independent_check.py", "data"],
    [sys.executable, "scripts/publish.py", "marts"],
):
    print(" ".join(command[:4]), flush=True)
    subprocess.run(command, check=True)
