"""Restart everything the cost breaker paused. Always run by a person, after finding the cause."""
import os

import boto3

aws = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
functions = aws.client("lambda")
for job in ("refresh", "collect", "transform", "health"):
    name = f"forecast-check-{job}"
    try:
        paused = functions.get_function_concurrency(FunctionName=name).get("ReservedConcurrentExecutions") == 0
    except functions.exceptions.ResourceNotFoundException:
        print(name, "does not exist")
        continue
    if paused:
        functions.delete_function_concurrency(FunctionName=name)
    print(name, "resumed" if paused else "was running")

stack = aws.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]
site = next(o["OutputValue"] for o in stack["Outputs"] if o["OutputKey"] == "DistributionId")
cdn = aws.client("cloudfront")
r = cdn.get_distribution_config(Id=site)
if r["DistributionConfig"]["Enabled"]:
    print("site was online")
else:
    r["DistributionConfig"]["Enabled"] = True
    cdn.update_distribution(Id=site, IfMatch=r["ETag"], DistributionConfig=r["DistributionConfig"])
    print("site coming back online, allow a few minutes")
