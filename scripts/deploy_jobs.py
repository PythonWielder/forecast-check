"""Build the job packages and deploy infra/jobs.yaml. Safe to repeat."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import boto3
import yaml

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
build = ROOT / "build/refresh"
shutil.rmtree(build, ignore_errors=True)
build.mkdir(parents=True)
shutil.copy("pipeline/refresh.py", build)
cities = yaml.safe_load(Path("config/locations.yml").read_text(encoding="utf-8"))["cities"]
(build / "locations.json").write_text(json.dumps(cities), encoding="utf-8")

session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
stack = session.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]
out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
aws = ["aws", "cloudformation", "--region", "us-east-1"]
subprocess.run([*aws, "package", "--template-file", "infra/jobs.yaml", "--s3-bucket", out["DataBucketName"],
                "--s3-prefix", "code", "--output-template-file", "build/jobs.yaml"], check=True, stdout=subprocess.DEVNULL)
subprocess.run([*aws, "deploy", "--stack-name", "forecast-check-jobs", "--template-file", "build/jobs.yaml",
                "--capabilities", "CAPABILITY_IAM", "--tags", "project=forecast-check", "--no-fail-on-empty-changeset",
                "--parameter-overrides", f"RawBucket={out['RawBucketName']}", f"DataBucket={out['DataBucketName']}"], check=True)
