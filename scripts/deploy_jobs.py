"""Build the job packages and deploy infra/jobs.yaml. Safe to repeat.

    python scripts/deploy_jobs.py
    python scripts/deploy_jobs.py CollectSchedule="rate(20 minutes)"     for a test; run it again without to go back
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import boto3
import yaml

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
DUCKDB = next(line for line in Path("requirements-dev.txt").read_text().split() if line.startswith("duckdb=="))
JOBS = {"refresh": ["refresh", "store"], "collect": ["collect", "store"], "transform": ["job", "transform", "parse"], "health": ["health", "store"]}
cities = json.dumps(yaml.safe_load(Path("config/locations.yml").read_text(encoding="utf-8"))["cities"])
for name, modules in JOBS.items():
    folder = ROOT / "build" / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for module in modules:
        shutil.copy(f"pipeline/{module}.py", folder)
    (folder / "locations.json").write_text(cities, encoding="utf-8")
# DuckDB for Lambda's processor, not this PC's
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-compile", "--only-binary", ":all:", "--python-version", "3.14", "--implementation", "cp",
                "--platform", "manylinux_2_28_aarch64", "--platform", "manylinux_2_26_aarch64", "--platform", "manylinux2014_aarch64",
                "--target", "build/transform", DUCKDB], check=True)

session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")


def outputs(name):
    return {o["OutputKey"]: o["OutputValue"] for o in session.client("cloudformation").describe_stacks(StackName=name)["Stacks"][0]["Outputs"]}


out = outputs("forecast-check")
# A deploy keeps old parameter values, so name every schedule each time
schedules = dict(re.findall(r'(\w+Schedule): \{ Type: String, Default: "([^"]+)"', Path("infra/jobs.yaml").read_text(encoding="utf-8")))
schedules.update(a.split("=", 1) for a in sys.argv[1:])
aws = ["aws", "cloudformation", "--region", "us-east-1"]
subprocess.run([*aws, "package", "--template-file", "infra/jobs.yaml", "--s3-bucket", out["DataBucketName"],
                "--s3-prefix", "code", "--output-template-file", "build/jobs.yaml"], check=True, stdout=subprocess.DEVNULL)
subprocess.run([*aws, "deploy", "--stack-name", "forecast-check-jobs", "--template-file", "build/jobs.yaml",
                "--capabilities", "CAPABILITY_IAM", "--tags", "project=forecast-check", "--no-fail-on-empty-changeset",
                "--parameter-overrides", f"RawBucket={out['RawBucketName']}", f"DataBucket={out['DataBucketName']}",
                f"AlertsTopic={outputs('forecast-check-guard')['AlertsTopicArn']}", *(f"{k}={v}" for k, v in schedules.items())], check=True)
