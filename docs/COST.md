# Cost

Target: under $2 a month. Prices are for us-east-1, read from AWS's price list on December 20, 2026. Usage was measured the same day.

## A normal month

| Item | Measured use | Cost before free allowances |
|---|---|---|
| Lambda compute | 162 GB-seconds a day: transform 58, collect 54, hourly refresh 49, health 1 | $0.06 |
| S3 requests | About 200 writes and listings and 500 reads a day | $0.04 |
| S3 storage | 136 MB, growing by about 0.7 MB a day | under $0.01 |
| CloudFront | Free plan, with no overage charges | $0 |
| Alarms | 8 of the 10 free ones | $0 |
| **Total** | | **About $0.11** |

Lambda's free allowance of 400,000 GB-seconds a month covers the compute about 80 times over, unless other projects in the account use it. The one-time history download cost less than $0.01 of the $5 limit: 270 small uploads.

The Explore page does its work in the visitor's browser. Each first visit downloads about 11 MB, so the Free plan's 100 GB a month covers roughly 9,000 of them.

Storage grows by about 250 MB a year, which adds less than $0.01 to the monthly bill each year.

**Still to do:** compare this with the first real bill.

## The worst month

This assumes every job runs nonstop for 30 days, which nothing in the design does.

| | Compute | Requests | Total |
|---|---|---|---|
| **No breaker at all** | 2.375 GB for 2,592,000 seconds: $82 | About $11 | **About $93** |
| **Usage alarms only**, with every job staying just under its limit all month | $35 | under $1 | **About $35** |
| **Alarms and the $10 project limit** | Pauses a day or so after reaching $10 | | **About $12** |

- The usage alarms stop a job that runs 6 times in an hour or too long in an hour. A job that trips one costs at most about $0.20 first.
- The $10 limit works only once AWS lists the `project` cost tag, which takes up to a day after the first resources. Until then the whole-account limit of $21 is the backstop.
- The transform uses 1,792 MB. At 3,008 MB it was faster, but the month without a breaker would have passed $100. It also refuses to run twice within five minutes, so a fast loop costs almost nothing.
