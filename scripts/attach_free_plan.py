"""Put the site's distribution on CloudFront's Free flat-rate plan. Safe to repeat. Never picks a paid tier."""
import os

import boto3

aws = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name="us-east-1")
stack = aws.client("cloudformation").describe_stacks(StackName="forecast-check")["Stacks"][0]
out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
plans = aws.client("pricing-plan-manager")

for s in plans.list_subscriptions()["subscriptionSummaries"]:
    if out["DistributionArn"] in str(s):
        print("Already attached:", s.get("planTier"), s.get("status"))
        break
else:
    r = plans.create_subscription(
        planFamily="CloudFront", planTier="FREE",
        resourceArns=[out["DistributionArn"], out["WebAclArn"]],
    )
    r.pop("ResponseMetadata")
    print(r)
